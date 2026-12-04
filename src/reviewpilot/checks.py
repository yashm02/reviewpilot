"""Deterministic checks the agent can run: a linter and the test suite.

Both run inside the sandbox. Their results are evidence the agent can cite,
and they also power the no-LLM baseline reviewer (`--provider static`).
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from reviewpilot.sandbox import RunResult


@dataclass
class LintIssue:
    path: str
    line: int
    code: str
    message: str


def lint_command(paths: list[str]) -> list[str]:
    return ["python", "-m", "ruff", "check", "--output-format", "json", "--exit-zero",
            "--select", "E,F,B,S,BLE,PLE", *(paths or ["."])]  # fmt: skip


def parse_lint(result: RunResult, root_prefix: str = "") -> list[LintIssue]:
    start = result.output.find("[")
    if start == -1:
        return []
    try:
        items = json.loads(result.output[start:])
    except json.JSONDecodeError:
        return []
    issues = []
    for item in items:
        path = item.get("filename", "")
        # ruff reports absolute paths inside the sandbox copy; keep them relative
        rel = path.split("/repo/", 1)[-1] if "/repo/" in path else path.removeprefix("/work/")
        issues.append(
            LintIssue(
                path=str(Path(rel)),
                line=item.get("location", {}).get("row", 0),
                code=item.get("code") or "",
                message=item.get("message", ""),
            )
        )
    return issues


def format_lint(issues: list[LintIssue]) -> str:
    if not issues:
        return "ruff: no issues"
    return "\n".join(f"{i.path}:{i.line}: {i.code} {i.message}" for i in issues)


def test_command(target: str | None = None) -> list[str]:
    return ["python", "-m", "pytest", "-q", "-rf", "--tb=short", "-p", "no:cacheprovider",
            *([target] if target else [])]  # fmt: skip


@dataclass
class TestSummary:
    passed: int
    failed: int
    errors: int
    failing: list[str]


_COUNTS = re.compile(r"(\d+) (passed|failed|error|errors)")
_FAILED = re.compile(r"^FAILED (\S+)", re.MULTILINE)


def parse_tests(result: RunResult) -> TestSummary:
    counts = {"passed": 0, "failed": 0, "errors": 0}
    for n, kind in _COUNTS.findall(result.output):
        counts["errors" if kind.startswith("error") else kind] += int(n)
    return TestSummary(
        counts["passed"], counts["failed"], counts["errors"], _FAILED.findall(result.output)
    )
