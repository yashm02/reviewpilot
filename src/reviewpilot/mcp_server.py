"""MCP server: the same review tools, for any MCP-capable AI app.

The Model Context Protocol is a standard way for AI applications (Claude
Desktop, Claude Code, IDE assistants...) to discover and call tools. Started
with `reviewpilot mcp` (stdio), this exposes:

  review_changes   — the full ReviewPilot agent on local changes (base...head)
  get_changes      — changed files and the diff
  read_file        — read part of a file at head
  search_code      — regex search at head
  run_checks       — linters + tests in the sandbox
  audit_project    — a whole-project audit (no diff needed)

So a user's own assistant can either ask ReviewPilot for a whole review, or act
as the reviewer itself using ReviewPilot's sandboxed tools.
"""

from pathlib import Path

from mcp.server.mcpserver import MCPServer

from reviewpilot import checks, sources
from reviewpilot.config import get_settings, make_provider, make_sandbox, provider_factory

server = MCPServer(
    "reviewpilot",
    instructions="Review code changes in a local git repository. Tests run in a sandbox.",
)


def _workspace(repo_path: str, base: str, head: str):
    return sources.local_workspace(Path(repo_path).expanduser().resolve(), base, head)


@server.tool()
def review_changes(repo_path: str, base: str = "main", head: str = "HEAD") -> str:
    """Run a full AI review of the changes on `head` since it branched from `base`.
    Returns the review as Markdown with findings, severities and suggested fixes."""
    from reviewpilot.agent import Budget, run_review
    from reviewpilot.report import to_markdown
    from reviewpilot.static_review import static_review

    settings = get_settings()
    ws = _workspace(repo_path, base, head)
    try:
        provider = make_provider(settings)
        sandbox = make_sandbox(settings)
        if provider is None:
            return to_markdown(static_review(ws, sandbox))
        budget = Budget(settings.max_turns, settings.max_tool_calls, settings.max_seconds)
        return to_markdown(run_review(ws, provider, sandbox, budget, settings.min_confidence))
    finally:
        sources.cleanup(ws)


@server.tool()
def get_changes(repo_path: str, base: str = "main", head: str = "HEAD") -> str:
    """List the changed files and show the unified diff of `base...head`."""
    ws = _workspace(repo_path, base, head)
    try:
        return ws.changed_files_summary() + "\n\n" + ws.diff.text
    finally:
        sources.cleanup(ws)


@server.tool()
def read_file(
    repo_path: str, path: str, start_line: int = 1, end_line: int = 200, head: str = "HEAD"
) -> str:
    """Read lines of a file as it is at `head`, with line numbers."""
    ws = _workspace(repo_path, head, head)
    try:
        return ws.read_file(path, start_line, end_line)
    finally:
        sources.cleanup(ws)


@server.tool()
def search_code(repo_path: str, pattern: str, glob: str = "", head: str = "HEAD") -> str:
    """Search the code at `head` with a regular expression."""
    ws = _workspace(repo_path, head, head)
    try:
        return ws.search(pattern, glob)
    finally:
        sources.cleanup(ws)


@server.tool()
def run_checks(repo_path: str, head: str = "HEAD") -> str:
    """Run the linter and the test suite on `head` inside the sandbox (no network)."""
    ws = _workspace(repo_path, head, head)
    try:
        sandbox = make_sandbox(get_settings())
        lint = checks.format_lint(checks.run_lint(sandbox, ws.root))
        tests = checks.run_tests(sandbox, ws.root).text()
        sandbox.close()
        return f"{lint}\n\n{tests}"
    finally:
        sources.cleanup(ws)


@server.tool()
def audit_project(project_path: str, url: str = "", max_areas: int = 10) -> str:
    """Audit a whole project folder (not a diff): automated checks, then an AI review
    area by area. Optionally also checks the live website at `url`. Returns Markdown."""
    from reviewpilot.audit import AuditOptions, run_audit
    from reviewpilot.report import audit_markdown

    settings = get_settings()
    sandbox = make_sandbox(settings)
    new_provider = provider_factory(settings)
    try:
        result = run_audit(
            Path(project_path).expanduser().resolve(), new_provider, sandbox,
            AuditOptions(max_areas=max_areas, min_confidence=settings.min_confidence,
                         url=url or None),
        )  # fmt: skip
        return audit_markdown(result)
    finally:
        sandbox.close()
