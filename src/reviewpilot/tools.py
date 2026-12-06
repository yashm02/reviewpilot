"""The tools the agents may call.

Each tool has a JSON schema (strict: every object closed with
additionalProperties=false, every field required) and a handler. Handlers never
raise into the agent loop: errors come back as text marked as an error, so the
model can correct itself (for example, ask for a file that exists).

Three tool sets:
  TOOLS           pull-request review — ends with submit_review
  OVERVIEW_TOOLS  audit, step 1: understand the project — ends with submit_overview
  AREA_TOOLS      audit, step 2: review one area — ends with submit_findings
A "submit" tool has no handler: calling it ends the loop with its arguments.
"""

from collections.abc import Callable
from dataclasses import dataclass

from reviewpilot import checks
from reviewpilot.workspace import Workspace, WorkspaceError


@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    handler: Callable[["ToolContext", dict], str] | None


@dataclass
class ToolContext:
    workspace: Workspace
    sandbox: object  # LocalSandbox | DockerSandbox
    inventory: object | None = None  # inventory.Inventory, for audits


def _obj(properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": required if required is not None else list(properties),
        "additionalProperties": False,
    }


# ------------------------------------------------------------------ handlers


def _list_changed_files(ctx: ToolContext, args: dict) -> str:
    return ctx.workspace.changed_files_summary()


def _get_diff(ctx: ToolContext, args: dict) -> str:
    return ctx.workspace.file_diff(args.get("path") or None)


def _read_file(ctx: ToolContext, args: dict) -> str:
    return ctx.workspace.read_file(args["path"], args["start_line"], args["end_line"])


def _search_code(ctx: ToolContext, args: dict) -> str:
    return ctx.workspace.search(args["pattern"], args.get("glob") or "")


def _run_linter(ctx: ToolContext, args: dict) -> str:
    return checks.format_lint(checks.run_lint(ctx.sandbox, ctx.workspace.root, args.get("paths")))


def _run_tests(ctx: ToolContext, args: dict) -> str:
    return checks.run_tests(ctx.sandbox, ctx.workspace.root, args.get("target") or None).text()


def _list_files(ctx: ToolContext, args: dict) -> str:
    if ctx.inventory is None:
        raise WorkspaceError("no project inventory available")
    return ctx.inventory.tree(prefix=(args.get("folder") or "").strip("/"))


# ------------------------------------------------------------------ schemas

_SEVERITY = {"type": "string", "enum": ["critical", "high", "medium", "low"]}
_CONFIDENCE = {"type": "number", "description": "0 to 1"}

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string", "description": "2-4 sentences: what the PR does and the overall assessment"},
        "verdict": {"type": "string", "enum": ["approve", "comment", "request_changes"]},
        "findings": {
            "type": "array",
            "items": _obj(
                {
                    "path": {"type": "string", "description": "File path as shown in the diff"},
                    "line": {"type": "integer", "description": "Line number in the NEW file"},
                    "severity": _SEVERITY,
                    "category": {"type": "string", "enum": ["bug", "security", "performance", "maintainability", "test"]},
                    "title": {"type": "string"},
                    "explanation": {"type": "string", "description": "What goes wrong, when, and why it matters"},
                    "suggestion": {"type": "string", "description": "Concrete fix, ideally corrected code"},
                    "confidence": _CONFIDENCE,
                }
            ),
        },
    },
    "required": ["summary", "verdict", "findings"],
    "additionalProperties": False,
}  # fmt: skip

OVERVIEW_SCHEMA = _obj(
    {
        "purpose": {"type": "string", "description": "What the project does and for whom, 2-3 sentences"},
        "tech_stack": {"type": "string", "description": "Languages, frameworks, database, hosting hints"},
        "critical_flows": {"type": "array", "items": {"type": "string"},
                           "description": "The flows where a bug would hurt most (login, payment, ...)"},
        "focus": {"type": "array", "items": {"type": "string"},
                  "description": "Specific risks reviewers should look for in this project"},
    }
)  # fmt: skip

FINDINGS_SCHEMA = _obj(
    {
        "summary": {"type": "string", "description": "1-3 sentences on this area's quality and main risks"},
        "findings": {
            "type": "array",
            "items": _obj(
                {
                    "path": {"type": "string", "description": "File path as listed"},
                    "line": {"type": "integer", "description": "Line number of the problem"},
                    "severity": _SEVERITY,
                    "category": {"type": "string", "enum": ["bug", "security", "performance", "maintainability", "accessibility", "seo"]},
                    "title": {"type": "string"},
                    "explanation": {"type": "string", "description": "What goes wrong, when, and why it matters"},
                    "suggestion": {"type": "string", "description": "Concrete fix, ideally corrected code"},
                    "evidence": {"type": "string", "description": "The exact line(s) of code the problem is on, copied from read_file output WITHOUT the line numbers"},
                    "confidence": _CONFIDENCE,
                }
            ),
        },
    }
)  # fmt: skip

# ------------------------------------------------------------------ tool sets

READ_FILE = Tool(
    "read_file",
    "Read lines of a file, with line numbers (at most 400 lines per call). Use it to see "
    "code, callers or definitions.",
    _obj({"path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}),
    _read_file,
)  # fmt: skip
SEARCH_CODE = Tool(
    "search_code",
    "Search the project's source files with a Python regular expression. Returns file:line: text.",
    _obj({"pattern": {"type": "string"},
          "glob": {"type": "string", "description": "File glob such as **/*.js, or empty for all source files"}}),
    _search_code,
)  # fmt: skip
LIST_FILES = Tool(
    "list_files",
    "List the project's source files with line counts, optionally only under a folder.",
    _obj({"folder": {"type": "string", "description": "Folder path, or empty for the whole project"}}),
    _list_files,
)  # fmt: skip

TOOLS: list[Tool] = [
    Tool(
        "list_changed_files",
        "List the files this pull request changes, with how many lines each adds.",
        _obj({}),
        _list_changed_files,
    ),
    Tool(
        "get_diff",
        "Show the unified diff, for one file (path) or for the whole pull request (empty path).",
        _obj({"path": {"type": "string", "description": "File path, or empty for all files"}}),
        _get_diff,
    ),
    READ_FILE,
    SEARCH_CODE,
    Tool(
        "run_linter",
        "Run the linter on the given paths, or on the whole project if the list is empty: ruff "
        "(errors, bugbear, security rules) for Python, Biome for JavaScript/TypeScript.",
        _obj({"paths": {"type": "array", "items": {"type": "string"}}}),
        _run_linter,
    ),
    Tool(
        "run_tests",
        "Run the project's tests in an isolated sandbox (no network): pytest for Python, the "
        "npm test script or node --test for JavaScript. Optionally one test file as target; "
        "empty target runs everything.",
        _obj({"target": {"type": "string"}}),
        _run_tests,
    ),
    Tool(
        "submit_review",
        "Submit the final review. Call this exactly once, at the end. Only include findings "
        "you verified, on lines this pull request changed.",
        REVIEW_SCHEMA,
        None,
    ),
]

OVERVIEW_TOOLS: list[Tool] = [
    LIST_FILES,
    READ_FILE,
    SEARCH_CODE,
    Tool(
        "submit_overview",
        "Submit your understanding of the project. Call this exactly once, at the end.",
        OVERVIEW_SCHEMA,
        None,
    ),
]

AREA_TOOLS: list[Tool] = [
    READ_FILE,
    SEARCH_CODE,
    LIST_FILES,
    Tool(
        "submit_findings",
        "Submit the problems you found in this area. Call this exactly once, at the end; an "
        "empty list if the code is sound. Every finding needs exact evidence.",
        FINDINGS_SCHEMA,
        None,
    ),
]

ALL_TOOL_SETS = [TOOLS, OVERVIEW_TOOLS, AREA_TOOLS]


def execute(
    ctx: ToolContext, name: str, args: dict, tools: list[Tool] | None = None
) -> tuple[str, bool]:
    """Run a tool from the given set (default: the PR review tools). Returns (output, is_error)."""
    tool = next((t for t in (tools or TOOLS) if t.name == name), None)
    if tool is None or tool.handler is None:
        return f"unknown tool: {name}", True
    try:
        return tool.handler(ctx, args or {}), False
    except (WorkspaceError, KeyError, TypeError, ValueError, OSError) as e:
        return f"error: {e}", True
