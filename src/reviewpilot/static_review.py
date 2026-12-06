"""Baseline reviewer with no LLM: linter + tests, mapped onto changed lines.

This is the yardstick for the agent. If the agent cannot beat "run ruff and
pytest and report what fails", it is not adding value.
"""

from pathlib import Path

from reviewpilot import checks
from reviewpilot.agent import AgentResult
from reviewpilot.models import Finding, Review
from reviewpilot.verify import verify_findings
from reviewpilot.workspace import Workspace


def _severity(issue: checks.LintIssue) -> tuple[str, str]:
    if issue.is_security:
        return "high", "security"
    if issue.tool == "ruff" and issue.code.startswith(("F", "B", "PLE", "BLE")):
        return "medium", "bug"
    if issue.tool == "biome" and issue.code.startswith(("correctness/", "suspicious/")):
        return "medium", "bug"
    return "low", "maintainability"


def static_review(workspace: Workspace, sandbox) -> AgentResult:
    import time

    started = time.perf_counter()
    root = workspace.root
    exts = checks.PY_EXTS | checks.JS_EXTS
    changed = [
        p for p, f in workspace.diff.files.items() if not f.is_removed and Path(p).suffix in exts
    ]
    findings: list[Finding] = []

    lint = checks.run_lint(sandbox, root, changed).issues if changed else []
    for issue in lint:
        if workspace.diff.near_change(issue.path, issue.line, tolerance=0):
            severity, category = _severity(issue)
            findings.append(
                Finding(
                    path=issue.path, line=issue.line, severity=severity, category=category,
                    title=f"{issue.code}: {issue.message}", explanation=issue.message,
                    suggestion="See the linter rule documentation.", confidence=0.6,
                )
            )  # fmt: skip

    tests = checks.run_tests(sandbox, root)
    first_change = next(
        (
            (p, min(f.added_lines | f.removed_at))
            for p, f in workspace.diff.files.items()
            if f.added_lines or f.removed_at
        ),
        None,
    )
    if tests.failed or tests.errors:
        if first_change:
            findings.append(
                Finding(
                    path=first_change[0], line=first_change[1], severity="high", category="test",
                    title=f"{tests.failed + tests.errors} test(s) fail after this change",
                    explanation="Failing: " + ", ".join(tests.failing[:5]),
                    suggestion="Fix the change or the tests.", confidence=0.9,
                )
            )  # fmt: skip

    kept, rejected = verify_findings(findings, workspace.diff)
    verdict = (
        "request_changes" if any(f.severity in ("high", "critical") for f in kept) else "comment"
    )
    summary = f"Static checks: {len(lint)} lint issue(s); tests: {tests.short()}."
    return AgentResult(
        review=Review(summary=summary, verdict=verdict if kept else "approve", findings=kept),
        status="completed", message="", provider="static", model="linters+tests", rejected=rejected,
        seconds=round(time.perf_counter() - started, 1),
    )  # fmt: skip
