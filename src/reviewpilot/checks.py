"""Deterministic checks: linters and test suites, for Python and JavaScript/TypeScript.

  Python      ruff (errors, bugbear, security rules)   pytest
  JS / TS     Biome (zero-config linter)               the project's `npm test`, or `node --test`

All of them run inside the sandbox. Their results are evidence the agent can
cite, and they also power the no-LLM baseline reviewer (`--provider static`).

Dependencies: tests often need the project's packages. Those are installed in a
separate setup step that has network access but runs no project code
(`npm ci --ignore-scripts`, `pip install --only-binary=:all:`); the tests then
run with the network switched off.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from reviewpilot.sandbox import RunResult

PY_EXTS = {".py"}
JS_EXTS = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
SKIP_DIRS = {
    ".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".mypy_cache", ".ruff_cache",
    ".pytest_cache", "dist", "build", ".next", ".nuxt", ".svelte-kit", "out", "coverage",
    "vendor", "bower_components", ".cache", ".turbo", "target", ".rp_deps",
}  # fmt: skip

# Asserts are how tests check things; flag them only in application code.
RUFF_TEST_IGNORES = (
    'lint.per-file-ignores = {"**/test_*.py" = ["S101"], "**/*_test.py" = ["S101"], '
    '"**/tests/**" = ["S101"], "**/conftest.py" = ["S101"]}'
)
NPM_DEFAULT_TEST = "no test specified"


# ------------------------------------------------------------------ project facts


def iter_files(root: Path, limit: int = 20_000):
    """Files under root, skipping dependency, build and cache folders."""
    count = 0
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if SKIP_DIRS & set(rel.parts[:-1]) or path.is_symlink() or not path.is_file():
            continue
        yield path
        count += 1
        if count >= limit:
            return


def languages(root: Path) -> set[str]:
    found = set()
    for path in iter_files(root):
        if path.suffix in PY_EXTS:
            found.add("python")
        elif path.suffix in JS_EXTS:
            found.add("javascript")
        if len(found) == 2:
            break
    return found


def package_json(root: Path) -> dict | None:
    file = root / "package.json"
    if not file.is_file():
        return None
    try:
        data = json.loads(file.read_text("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


# ------------------------------------------------------------------ linters


@dataclass
class LintIssue:
    path: str
    line: int
    code: str
    message: str
    tool: str = "ruff"
    severity: str = "warning"

    @property
    def is_security(self) -> bool:
        if self.tool == "ruff":
            return self.code.startswith("S")
        return self.code.startswith("security/")


@dataclass
class LintReport:
    issues: list[LintIssue] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def lint_command(paths: list[str]) -> list[str]:
    return ["python", "-m", "ruff", "check", "--output-format", "json", "--exit-zero",
            "--select", "E,F,B,S,BLE,PLE", "--config", RUFF_TEST_IGNORES,
            *(paths or ["."])]  # fmt: skip


# Biome assumes ES modules, so it calls "use strict" redundant in CommonJS files; and
# unused parameters are normal in route handlers with a fixed signature. Both are noise.
BIOME_SKIP = ["suspicious/noRedundantUseStrict", "correctness/noUnusedFunctionParameters"]


def biome_command(paths: list[str]) -> list[str]:
    return ["biome", "lint", "--reporter=json", "--max-diagnostics=500",
            "--diagnostic-level=warn", "--no-errors-on-unmatched",
            *(f"--skip={rule}" for rule in BIOME_SKIP), *(paths or ["."])]  # fmt: skip


def _json_from(output: str, opener: str):
    start = output.find(opener)
    if start == -1:
        return None
    try:
        value, _end = json.JSONDecoder().raw_decode(output[start:])
        return value
    except json.JSONDecodeError:
        return None


def _rel(path: str) -> str:
    # tools may report absolute paths inside the sandbox copy; keep them relative
    if "/repo/" in path:
        path = path.split("/repo/", 1)[-1]
    return str(Path(path.removeprefix("/work/")))


def parse_lint(result: RunResult) -> list[LintIssue]:
    """ruff --output-format json"""
    items = _json_from(result.output, "[")
    if not isinstance(items, list):
        return []
    return [
        LintIssue(
            path=_rel(item.get("filename", "")),
            line=item.get("location", {}).get("row", 0),
            code=item.get("code") or "",
            message=item.get("message", ""),
        )
        for item in items
        if isinstance(item, dict)
    ]


def parse_biome(result: RunResult) -> list[LintIssue]:
    """biome lint --reporter=json"""
    data = _json_from(result.output, '{"summary"')
    if not isinstance(data, dict):
        return []
    issues = []
    for d in data.get("diagnostics", []):
        loc = d.get("location") or {}
        if not loc.get("path"):
            continue
        issues.append(
            LintIssue(
                path=_rel(loc["path"]),
                line=(loc.get("start") or {}).get("line", 0),
                code=(d.get("category") or "").removeprefix("lint/"),
                message=d.get("message", ""),
                tool="biome",
                severity=d.get("severity", "warning"),
            )
        )
    return issues


def run_lint(sandbox, root: Path, paths: list[str] | None = None) -> LintReport:
    """Lint the given files (or the whole project) with the right tool per language."""
    paths = paths or []
    report = LintReport()
    if paths:
        py = [p for p in paths if Path(p).suffix in PY_EXTS]
        js = [p for p in paths if Path(p).suffix in JS_EXTS]
        run_py, run_js = bool(py), bool(js)
    else:
        langs = languages(root)
        py, js = [], []
        run_py, run_js = "python" in langs, "javascript" in langs
    if run_py:
        result = sandbox.run(root, lint_command(py))
        if result.timed_out:
            report.notes.append("ruff timed out")
        report.issues += parse_lint(result)
    if run_js:
        result = sandbox.run(root, biome_command(js))
        if result.exit_code == 127:
            report.notes.append("biome is not available in this sandbox")
        elif result.timed_out:
            report.notes.append("biome timed out")
        report.issues += parse_biome(result)
    if not run_py and not run_js:
        report.notes.append("no Python or JavaScript/TypeScript files to lint")
    return report


def format_lint(report: "LintReport | list[LintIssue]") -> str:
    if isinstance(report, list):
        report = LintReport(report)
    lines = [f"{i.path}:{i.line}: [{i.tool}] {i.code} {i.message}" for i in report.issues]
    lines += [f"note: {n}" for n in report.notes]
    return "\n".join(lines) or "linters: no issues"


# ------------------------------------------------------------------ tests


def test_command(target: str | None = None) -> list[str]:
    return ["python", "-m", "pytest", "-q", "-rf", "--tb=short", "-p", "no:cacheprovider",
            *([target] if target else [])]  # fmt: skip


@dataclass
class TestRun:
    """One test command, with the optional dependency-install step it needs."""

    __test__ = False  # not a pytest test class

    label: str
    command: list[str]
    setup: list[str] | None = None
    env: dict[str, str] = field(default_factory=dict)


_JS_TEST_NAME = re.compile(r"\.(test|spec)\.[cm]?[jt]sx?$")


def _has_python_tests(root: Path) -> bool:
    return any(
        p.suffix == ".py" and (p.name.startswith("test_") or p.stem.endswith("_test"))
        for p in iter_files(root)
    )


def _has_js_tests(root: Path) -> bool:
    return any(
        p.suffix in JS_EXTS and (_JS_TEST_NAME.search(p.name) or p.parent.name == "test")
        for p in iter_files(root)
    )


def plan_tests(root: Path, target: str | None = None) -> list[TestRun]:
    """Decide how to run this project's tests."""
    runs: list[TestRun] = []
    target_ext = Path(target).suffix if target else ""
    want_py = not target or target_ext in PY_EXTS or "::" in target
    want_js = not target or target_ext in JS_EXTS

    if want_py and _has_python_tests(root):
        setup, env = None, {}
        req = next(
            (r for r in ("requirements.txt", "requirements-dev.txt") if (root / r).is_file()), None
        )
        if req:
            setup = ["python", "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                     "--only-binary=:all:", "--target", ".rp_deps", "-r", req]  # fmt: skip
            env = {"PYTHONPATH": ".rp_deps"}
        runs.append(TestRun("pytest", test_command(target), setup, env))

    pkg = package_json(root)
    if want_js and (pkg is not None or _has_js_tests(root)):
        script = ((pkg or {}).get("scripts") or {}).get("test", "")
        if target and target_ext in JS_EXTS:
            command = ["node", "--test", target]
        elif script and NPM_DEFAULT_TEST not in script:
            command = ["npm", "test", "--silent"]
        elif _has_js_tests(root):
            command = ["node", "--test"]
        else:
            command = None
        if command:
            setup = None
            deps = (pkg or {}).get("dependencies") or (pkg or {}).get("devDependencies")
            if deps and not (root / "node_modules").is_dir():
                verb = "ci" if (root / "package-lock.json").is_file() else "install"
                setup = ["npm", verb, "--ignore-scripts", "--no-audit", "--no-fund"]
            runs.append(TestRun("javascript", command, setup))
    return runs


@dataclass
class TestSummary:
    __test__ = False

    passed: int
    failed: int
    errors: int
    failing: list[str]


_COUNTS = re.compile(r"(\d+) (passed|failed|error|errors)")
_FAILED = re.compile(r"^FAILED (\S+)", re.MULTILINE)
_NODE = re.compile(r"^[#ℹ] (pass|fail|cancelled) (\d+)", re.MULTILINE)
_NODE_FAILING = re.compile(r"^\s*(?:not ok \d+ - |✖ )(.+?)(?: \(\d[\d.]*m?s\))?$", re.MULTILINE)
_JEST = re.compile(r"Tests:?\s+(?:(\d+) failed[,|]?\s*)?(\d+) passed", re.IGNORECASE)


def parse_tests(result: RunResult) -> TestSummary:
    out = result.output
    counts = {"passed": 0, "failed": 0, "errors": 0}
    failing: list[str] = []
    node = _NODE.findall(out)
    jest = _JEST.search(out)
    is_pytest = "pytest" in result.command
    if node and not is_pytest:  # node --test (tap or spec reporter)
        for kind, n in node:
            counts["passed" if kind == "pass" else "failed"] += int(n)
        names = (f.strip() for f in _NODE_FAILING.findall(out))
        failing = [n for n in dict.fromkeys(names) if n and not n.startswith("failing tests")][:20]
    elif jest and not is_pytest:  # jest / vitest summaries
        counts["failed"] = int(jest.group(1) or 0)
        counts["passed"] = int(jest.group(2))
    else:  # pytest
        for n, kind in _COUNTS.findall(out):
            counts["errors" if kind.startswith("error") else kind] += int(n)
        failing = _FAILED.findall(out)
    if result.exit_code != 0 and not (counts["failed"] or counts["errors"]):
        counts["errors"] = 1  # the run failed without a parsable summary (crash, setup...)
    return TestSummary(counts["passed"], counts["failed"], counts["errors"], failing)


@dataclass
class TestReport:
    __test__ = False

    runs: list[tuple[TestRun, RunResult, TestSummary]] = field(default_factory=list)

    @property
    def passed(self) -> int:
        return sum(s.passed for _r, _res, s in self.runs)

    @property
    def failed(self) -> int:
        return sum(s.failed for _r, _res, s in self.runs)

    @property
    def errors(self) -> int:
        return sum(s.errors for _r, _res, s in self.runs)

    @property
    def failing(self) -> list[str]:
        return [f for _r, _res, s in self.runs for f in s.failing]

    def short(self) -> str:
        if not self.runs:
            return "no tests found"
        return "; ".join(
            f"{run.label}: {s.passed} passed, {s.failed} failed"
            + (f", {s.errors} errors" if s.errors else "")
            for run, _res, s in self.runs
        )

    def text(self) -> str:
        if not self.runs:
            return "No tests found (looked for pytest tests, an npm test script, *.test.js files)."
        return "\n\n".join(res.summary() for _run, res, _s in self.runs)


def run_tests(sandbox, root: Path, target: str | None = None) -> TestReport:
    report = TestReport()
    for run in plan_tests(root, target):
        result = sandbox.run(root, run.command, setup=run.setup, env=run.env)
        report.runs.append((run, result, parse_tests(result)))
    return report
