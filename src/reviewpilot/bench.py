"""Seeded-bug benchmark: does the reviewer find real bugs without crying wolf?

For every case in bench/cases/*.yaml:
  1. copy bench/sample_app into a fresh git repo, commit it on `main`;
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
from reviewpilot.config import get_settings, make_provider, make_sandbox

BENCH = Path("bench")
GIT = ["git", "-c", "user.name=bench", "-c", "user.email=bench@example.com"]


def load_cases(ids: list[str] | None = None) -> list[dict]:
    cases = []
    for f in sorted((BENCH / "cases").glob("*.yaml")):
        cases += yaml.safe_load(f.read_text("utf-8"))["cases"]
    return [c for c in cases if not ids or c["id"] in ids]


def build_repo(case: dict) -> tuple[Path, int | None]:
    """Create the repo for a case. Returns (repo path, expected bug line or None)."""
    tmp = Path(tempfile.mkdtemp(prefix="reviewpilot-bench-"))
    repo = tmp / "repo"
    shutil.copytree(
        BENCH / "sample_app", repo, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache")
    )
    run = lambda *a: subprocess.run([*GIT, "-C", str(repo), *a], check=True, capture_output=True)  # noqa: E731
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    run("add", "-A")
    run("commit", "-q", "-m", "base")
    run("checkout", "-q", "-b", "pr")
    for edit in case["edits"]:
        path = repo / edit["file"]
        text = path.read_text("utf-8")
        if text.count(edit["find"]) != 1:
            raise ValueError(f"{case['id']}: edit text must occur exactly once in {edit['file']}")
        path.write_text(text.replace(edit["find"], edit["replace"]), "utf-8")
    run("add", "-A")
    run("commit", "-q", "-m", f"{case['title']}\n\n{case.get('description', '')}")

    expect = case.get("expect")
    if not expect:
        return repo, None
    new_text = (repo / expect["file"]).read_text("utf-8")
    index = new_text.find(expect["line_contains"])
    if index == -1:
        raise ValueError(f"{case['id']}: expected text not found in {expect['file']}")
    return repo, new_text[:index].count("\n") + 1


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
