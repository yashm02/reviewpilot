"""Baseline reviewer with no LLM: linter + tests, mapped onto changed lines.

This is the yardstick for the agent. If the agent cannot beat "run ruff and
pytest and report what fails", it is not adding value.
"""

from reviewpilot import checks
from reviewpilot.agent import AgentResult
from reviewpilot.models import Finding, Review
from reviewpilot.verify import verify_findings
from reviewpilot.workspace import Workspace


def _severity(code: str) -> tuple[str, str]:
    if code.startswith("S"):
        return "high", "security"
    if code.startswith(("F", "B", "PLE", "BLE")):
        return "medium", "bug"
    return "low", "maintainability"


def static_review(workspace: Workspace, sandbox) -> AgentResult:
    import time

    started = time.perf_counter()
    root = workspace.root
    changed = [p for p, f in workspace.diff.files.items() if not f.is_removed and p.endswith(".py")]
    findings: list[Finding] = []

    lint = checks.parse_lint(sandbox.run(root, checks.lint_command(changed)))
    for issue in lint:
        if workspace.diff.near_change(issue.path, issue.line, tolerance=0):
            severity, category = _severity(issue.code)
            findings.append(
                Finding(
                    path=issue.path, line=issue.line, severity=severity, category=category,
                    title=f"{issue.code}: {issue.message}", explanation=issue.message,
                    suggestion="See the linter rule documentation.", confidence=0.6,
                )
            )  # fmt: skip

    tests = checks.parse_tests(sandbox.run(root, checks.test_command()))
    first_change = next(
        ((p, min(f.added_lines)) for p, f in workspace.diff.files.items() if f.added_lines), None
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
    summary = (
        f"Static checks: {len(lint)} lint issue(s), "
        f"tests {tests.passed} passed / {tests.failed} failed."
    )
    return AgentResult(
        review=Review(summary=summary, verdict=verdict if kept else "approve", findings=kept),
        status="completed", message="", provider="static", model="ruff+pytest", rejected=rejected,
        seconds=round(time.perf_counter() - started, 1),
    )  # fmt: skip
