"""The tools the review agent may call.

Each tool has a JSON schema (strict: every object closed with
additionalProperties=false, every field required) and a handler. Handlers never
raise into the agent loop: errors come back as text marked as an error, so the
model can correct itself (for example, ask for a file that exists).

`submit_review` is special: calling it ends the review.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass

from reviewpilot import checks
from reviewpilot.models import Review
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


def _obj(properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": required if required is not None else list(properties),
        "additionalProperties": False,
    }


def _list_changed_files(ctx: ToolContext, args: dict) -> str:
    return ctx.workspace.changed_files_summary()


def _get_diff(ctx: ToolContext, args: dict) -> str:
    return ctx.workspace.file_diff(args.get("path") or None)


def _read_file(ctx: ToolContext, args: dict) -> str:
    return ctx.workspace.read_file(args["path"], args["start_line"], args["end_line"])


def _search_code(ctx: ToolContext, args: dict) -> str:
    return ctx.workspace.search(args["pattern"], args.get("glob") or "**/*.py")


def _run_linter(ctx: ToolContext, args: dict) -> str:
    result = ctx.sandbox.run(ctx.workspace.root, checks.lint_command(args.get("paths") or []))
    if result.timed_out:
        return "linter timed out"
    return checks.format_lint(checks.parse_lint(result))


def _run_tests(ctx: ToolContext, args: dict) -> str:
    result = ctx.sandbox.run(ctx.workspace.root, checks.test_command(args.get("target") or None))
    return result.summary()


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
                    "severity": {"type": "string", "enum": ["critical", "high", "medium", "low"]},
                    "category": {"type": "string", "enum": ["bug", "security", "performance", "maintainability", "test"]},
                    "title": {"type": "string"},
                    "explanation": {"type": "string", "description": "What goes wrong, when, and why it matters"},
                    "suggestion": {"type": "string", "description": "Concrete fix, ideally corrected code"},
                    "confidence": {"type": "number", "description": "0 to 1"},
                }
            ),
        },
    },
    "required": ["summary", "verdict", "findings"],
    "additionalProperties": False,
}  # fmt: skip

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
    Tool(
        "read_file",
        "Read lines of a file in the NEW version of the repository, with line numbers. "
        "Use it to see the code around a change, callers, or definitions.",
        _obj(
            {
                "path": {"type": "string"},
                "start_line": {"type": "integer"},
                "end_line": {"type": "integer"},
            }
        ),
        _read_file,
    ),
    Tool(
        "search_code",
        "Search the repository with a Python regular expression. Returns file:line: text.",
        _obj(
            {
                "pattern": {"type": "string"},
                "glob": {"type": "string", "description": "File glob, e.g. **/*.py"},
            }
        ),
        _search_code,
    ),
    Tool(
        "run_linter",
        "Run the ruff linter (errors, bugbear and security rules) on the given paths, "
        "or on the whole repository if the list is empty.",
        _obj({"paths": {"type": "array", "items": {"type": "string"}}}),
        _run_linter,
    ),
    Tool(
        "run_tests",
        "Run the test suite with pytest in an isolated sandbox (no network). Optionally a "
        "single test file or test id as target; empty target runs everything.",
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

TOOLS_BY_NAME = {t.name: t for t in TOOLS}


def execute(ctx: ToolContext, name: str, args: dict) -> tuple[str, bool]:
    """Run a tool. Returns (output, is_error)."""
    tool = TOOLS_BY_NAME.get(name)
    if tool is None or tool.handler is None:
        return f"unknown tool: {name}", True
    try:
        return tool.handler(ctx, args or {}), False
    except (WorkspaceError, KeyError, TypeError, ValueError) as e:
        return f"error: {e}", True


def parse_review(args: dict) -> Review:
    return Review.model_validate(json.loads(json.dumps(args)))
