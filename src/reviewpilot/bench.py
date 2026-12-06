"""Seeded-bug benchmark: does the reviewer find real bugs without crying wolf?

For every case in bench/cases/*.yaml:
  1. copy the case's app (bench/sample_app: Python; bench/js_app: a Node.js
     website) into a fresh git repo, commit it on `main`;
  2. apply the case's edits on a branch `pr` and commit them (the "pull request");
  3. review `main...pr` with the chosen reviewer;
  4. score it.

Metrics:
  recall       — bug cases where a finding lands on the planted bug (same file, ±3 lines)
  false alarms — clean cases that got any medium-or-worse finding
  extra        — findings on bug cases that do not match the planted bug (not
                 necessarily wrong: a reviewer may spot a second real issue)
  plus turns, tool calls, tokens and seconds per case.
Planted-bug locations are found by text, so editing the sample app does not
silently shift expected line numbers.
"""

import json
import shutil
import statistics
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

import yaml

from reviewpilot import sources
from reviewpilot.config import get_settings, make_provider, make_sandbox, provider_factory

BENCH = Path("bench")
GIT = ["git", "-c", "user.name=bench", "-c", "user.email=bench@example.com"]


def load_cases(ids: list[str] | None = None) -> list[dict]:
    cases = []
    for f in sorted((BENCH / "cases").glob("*.yaml")):
        cases += yaml.safe_load(f.read_text("utf-8"))["cases"]
    return [c for c in cases if not ids or c["id"] in ids]


IGNORE = shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules")


def apply_edits(root: Path, case: dict) -> None:
    """Apply a case's edits: exact find/replace (find must occur once), or a new
    file from `content` / `content_file` (a path under bench/)."""
    for edit in case["edits"]:
        path = root / edit["file"]
        if "content" in edit or "content_file" in edit:
            if path.exists():
                raise ValueError(f"{case['id']}: {edit['file']} already exists")
            path.parent.mkdir(parents=True, exist_ok=True)
            text = edit.get("content") or (BENCH / edit["content_file"]).read_text("utf-8")
            path.write_text(text, "utf-8")
            continue
        text = path.read_text("utf-8")
        if text.count(edit["find"]) != 1:
            raise ValueError(f"{case['id']}: edit text must occur exactly once in {edit['file']}")
        path.write_text(text.replace(edit["find"], edit["replace"]), "utf-8")


def locate(root: Path, file: str, line_contains: str, case_id: str = "") -> int:
    """Line number (1-based) of the first line containing the text."""
    text = (root / file).read_text("utf-8")
    index = text.find(line_contains)
    if index == -1:
        raise ValueError(f"{case_id}: expected text not found in {file}: {line_contains!r}")
    return text[:index].count("\n") + 1


def build_repo(case: dict) -> tuple[Path, int | None]:
    """Create the repo for a case. Returns (repo path, expected bug line or None)."""
    tmp = Path(tempfile.mkdtemp(prefix="reviewpilot-bench-"))
    repo = tmp / "repo"
    shutil.copytree(BENCH / case.get("app", "sample_app"), repo, ignore=IGNORE)
    run = lambda *a: subprocess.run([*GIT, "-C", str(repo), *a], check=True, capture_output=True)  # noqa: E731
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    run("add", "-A")
    run("commit", "-q", "-m", "base")
    run("checkout", "-q", "-b", "pr")
    apply_edits(repo, case)
    run("add", "-A")
    run("commit", "-q", "-m", f"{case['title']}\n\n{case.get('description', '')}")

    expect = case.get("expect")
    if not expect:
        return repo, None
    return repo, locate(repo, expect["file"], expect["line_contains"], case["id"])


def score_case(case: dict, expected_line: int | None, findings: list) -> dict:
    expect = case.get("expect")
    if expect is None:
        serious = [f for f in findings if f.severity in ("critical", "high", "medium")]
        return {"clean": True, "false_alarm": bool(serious), "matched": 0, "extra": len(findings)}
    hits = [f for f in findings if f.path == expect["file"] and abs(f.line - expected_line) <= 3]
    return {
        "clean": False,
        "found": bool(hits),
        "matched": len(hits),
        "extra": len(findings) - len(hits),
    }


def run_bench(provider_choice=None, sandbox_choice=None, ids=None, repeat: int = 1) -> int:
    from reviewpilot.agent import Budget, run_review
    from reviewpilot.static_review import static_review

    settings = get_settings()
    rows = []
    name = None
    runs = [(n, case) for n in range(1, repeat + 1) for case in load_cases(ids)]
    for run_no, case in runs:
        repo, line = build_repo(case)
        ws = sources.local_workspace(repo, "main", "pr")
        try:
            provider = make_provider(settings, provider_choice)  # fresh conversation per case
            sandbox = make_sandbox(settings, sandbox_choice)
            if provider is None:
                result = static_review(ws, sandbox)
            else:
                budget = Budget(settings.max_turns, settings.max_tool_calls, settings.max_seconds)
                result = run_review(ws, provider, sandbox, budget, settings.min_confidence)
        finally:
            sources.cleanup(ws)
            shutil.rmtree(repo.parent, ignore_errors=True)
        name = f"{result.provider} ({result.model})"
        row = {
            "id": case["id"],
            "run": run_no,
            "status": result.status,
            "message": result.message,
            "turns": result.turns,
            "tool_calls": len(result.steps),
            "tools_used": sorted({s.tool for s in result.steps}),
            "tokens": result.usage.get("input_tokens", 0) + result.usage.get("output_tokens", 0),
            "seconds": result.seconds,
            "rejected": len(result.rejected),
            "findings": [
                f"{f.path}:{f.line} {f.severity} {f.title}" for f in result.review.findings
            ],
            **score_case(case, line, result.review.findings),
        }
        rows.append(row)
        mark = (
            ("FALSE ALARM" if row["false_alarm"] else "ok (clean)")
            if row["clean"]
            else ("FOUND" if row["found"] else "missed")
        )
        print(
            f"  [{run_no}] {case['id']:24} {mark:12} {row['status']:10} "
            f"turns={row['turns']} tools={row['tool_calls']} {row['seconds']}s",
            flush=True,
        )

    summary = summarise(rows)
    print(f"\nReviewer: {name}")
    for k, v in summary.items():
        print(f"  {k:22} {v}")
    out = BENCH / "results"
    out.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (out / f"{stamp}.json").write_text(
        json.dumps({"reviewer": name, "summary": summary, "rows": rows}, indent=2)
    )
    (out / "latest.md").write_text(markdown(name, summary, rows))
    print(f"\nSaved bench/results/{stamp}.json and bench/results/latest.md")
    return 0


def summarise(rows: list[dict]) -> dict:
    bugs = [r for r in rows if not r["clean"]]
    clean = [r for r in rows if r["clean"]]
    runs = max((r.get("run", 1) for r in rows), default=1)
    per_run = [
        sum(r["found"] for r in bugs if r.get("run", 1) == n)
        / max(1, sum(1 for r in bugs if r.get("run", 1) == n))
        for n in range(1, runs + 1)
    ]
    return {
        "runs": runs,
        "recall_per_run": [round(x, 3) for x in per_run],
        "bug_cases": len(bugs),
        "recall": round(sum(r["found"] for r in bugs) / len(bugs), 3) if bugs else None,
        "clean_cases": len(clean),
        "false_alarm_rate": round(sum(r["false_alarm"] for r in clean) / len(clean), 3)
        if clean
        else None,
        "extra_findings": sum(r["extra"] for r in bugs),
        "errors": sum(r["status"] == "error" for r in rows),
        "median_turns": statistics.median(r["turns"] for r in rows) if rows else None,
        "median_tool_calls": statistics.median(r["tool_calls"] for r in rows) if rows else None,
        "median_seconds": statistics.median(r["seconds"] for r in rows) if rows else None,
        "total_tokens": sum(r["tokens"] for r in rows),
    }


def markdown(name: str, summary: dict, rows: list[dict]) -> str:
    lines = [f"# Benchmark: {name}", "", "| metric | value |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in summary.items()]
    lines += ["", "| case | found in runs |", "|---|---|"]
    for case_id in dict.fromkeys(r["id"] for r in rows):
        rs = [r for r in rows if r["id"] == case_id]
        if rs[0]["clean"]:
            ok = sum(not r["false_alarm"] for r in rs)
            lines.append(f"| {case_id} (clean) | no false alarm in {ok}/{len(rs)} |")
        else:
            lines.append(f"| {case_id} | {sum(r['found'] for r in rs)}/{len(rs)} |")
    lines += [
        "",
        "| run | case | result | status | turns | tool calls | findings |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        result = (
            ("false alarm" if r["false_alarm"] else "clean ✓")
            if r["clean"]
            else ("found ✓" if r["found"] else "missed")
        )
        lines.append(
            f"| {r.get('run', 1)} | {r['id']} | {result} | {r['status']} | {r['turns']} "
            f"| {r['tool_calls']} | {len(r['findings'])} |"
        )
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ audit benchmark
#
# bench/audit/*.yaml: whole projects to audit. A case copies an app, applies edits
# that plant issues, and lists where each planted issue is. An issue counts as
# found when any finding (AI or automated check) is on the same file within 5
# lines. A case with no issues measures noise: every finding there is listed
# for a human to judge.


# Audit findings often point at the start of the vulnerable function rather than the
# exact line, so audits allow 5 lines (pull-request reviews: 3).
AUDIT_TOLERANCE = 5


def load_audit_cases(ids: list[str] | None = None) -> list[dict]:
    cases = []
    for f in sorted((BENCH / "audit").glob("*.yaml")):
        cases += yaml.safe_load(f.read_text("utf-8"))["cases"]
    return [c for c in cases if not ids or c["id"] in ids]


def build_audit_project(case: dict) -> tuple[Path, dict[str, int]]:
    root = Path(tempfile.mkdtemp(prefix="reviewpilot-audit-")) / case["app"]
    shutil.copytree(BENCH / case["app"], root, ignore=IGNORE)
    apply_edits(root, case)
    lines = {
        issue["id"]: locate(root, issue["file"], issue["line_contains"], case["id"])
        for issue in case.get("issues", [])
    }
    return root, lines


def score_audit(case: dict, lines: dict[str, int], findings: list) -> dict:
    issues = []
    matched = set()
    for issue in case.get("issues", []):
        hits = [
            (i, f) for i, f in enumerate(findings)
            if f.path == issue["file"]
            and f.line
            and abs(f.line - lines[issue["id"]]) <= AUDIT_TOLERANCE
        ]  # fmt: skip
        matched |= {i for i, _f in hits}
        issues.append({
            "id": issue["id"], "kind": issue.get("kind", ""), "found": bool(hits),
            "sources": sorted({f.source for _i, f in hits}),
        })  # fmt: skip
    extra = [
        f"{f.path}:{f.line} [{f.source}] {f.severity} {f.title}"
        for i, f in enumerate(findings) if i not in matched
    ]  # fmt: skip
    return {"issues": issues, "extra": extra}


def run_audit_bench(
    provider_choice=None, sandbox_choice=None, repeat: int = 1, ids=None, passes: int = 1
) -> int:
    from reviewpilot.audit import AuditOptions, run_audit

    settings = get_settings()
    out_rows = []
    name = None
    for run_no in range(1, repeat + 1):
        for case in load_audit_cases(ids):
            root, lines = build_audit_project(case)
            sandbox = make_sandbox(settings, sandbox_choice)
            options = AuditOptions(
                min_confidence=settings.min_confidence,
                max_areas=case.get("max_areas", 10),
                passes=passes,
            )
            try:
                result = run_audit(
                    root, provider_factory(settings, provider_choice), sandbox, options,
                    log=lambda m: print(f"    {m}", flush=True),
                )  # fmt: skip
            finally:
                sandbox.close()
                shutil.rmtree(root.parent, ignore_errors=True)
            name = f"{result.provider} ({result.model})"
            scored = score_audit(case, lines, result.findings)
            found = sum(i["found"] for i in scored["issues"])
            total = len(scored["issues"])
            row = {
                "id": case["id"], "run": run_no, "found": found, "total": total,
                "issues": scored["issues"], "extra": scored["extra"],
                "areas": [(r.area.name, r.status, r.findings) for r in result.area_results],
                "errors": sum(r.status == "error" for r in result.area_results),
                "tokens": sum(result.usage.values()),
                "seconds": result.seconds, "rejected": len(result.rejected),
                "rejected_details": [
                    f"{r.finding.path}:{r.finding.line} [{r.finding.source}] "
                    f"{r.finding.title}: {r.reason}"
                    + (f" (quoted: {r.finding.evidence[:120]!r})" if "evidence" in r.reason else "")
                    for r in result.rejected
                ],
                "tests": result.tests.short() if result.tests else "",
            }  # fmt: skip
            out_rows.append(row)
            print(
                f"  [{run_no}] {case['id']:28} found {found}/{total}  extra {len(row['extra'])}  "
                f"errors {row['errors']}  {row['seconds']}s",
                flush=True,
            )
    out = BENCH / "results"
    out.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    data = {"reviewer": name, "rows": out_rows}
    (out / f"audit-{stamp}.json").write_text(json.dumps(data, indent=2))
    (out / "audit-latest.md").write_text(audit_markdown(name, out_rows))
    print(f"\nSaved bench/results/audit-{stamp}.json and bench/results/audit-latest.md")
    return 0


def audit_markdown(name: str, rows: list[dict]) -> str:
    lines = [f"# Audit benchmark: {name}", ""]
    for case_id in dict.fromkeys(r["id"] for r in rows):
        rs = [r for r in rows if r["id"] == case_id]
        total = rs[0]["total"]
        lines += [f"## {case_id}", ""]
        if total:
            per_run = ", ".join(f"{r['found']}/{total}" for r in rs)
            lines += [f"Planted issues found per run: {per_run}", ""]
            lines += ["| issue | kind | found in runs | found by |", "|---|---|---|---|"]
            for k, issue in enumerate(rs[0]["issues"]):
                hits = [r["issues"][k] for r in rs]
                sources = sorted({s for h in hits for s in h["sources"]})
                found = sum(h["found"] for h in hits)
                lines.append(
                    f"| {issue['id']} | {issue['kind']} | {found}/{len(rs)} "
                    f"| {', '.join(sources) or '–'} |"
                )
            lines.append("")
        for r in rs:
            lines += [
                f"Run {r['run']}: {len(r['extra'])} other finding(s), "
                f"{r['errors']} area error(s), {r['seconds']}s, {r['tokens']:,} tokens, "
                f"tests: {r['tests']}",
                "",
            ]
            lines += [f"- {e}" for e in r["extra"]] + [""]
            if r.get("rejected_details"):
                lines += ["Removed by verification or as duplicates:", ""]
                lines += [f"- {e}" for e in r["rejected_details"]] + [""]
    return "\n".join(lines)
