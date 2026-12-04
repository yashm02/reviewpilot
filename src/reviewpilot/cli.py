"""Command line: `uv run reviewpilot <command>`.

review --repo PATH --base main          review local changes (base...HEAD)
review --pr owner/repo#12 [--post]      review a GitHub pull request; --post asks
                                        you to confirm, then posts inline comments
bench [--provider P] [--case ID]        run the seeded-bug benchmark
sandbox-build                           build the Docker image checks run in
mcp                                     start the MCP server (stdio)
"""

import argparse
import json
import sys
from pathlib import Path

from reviewpilot.config import get_settings, make_provider, make_sandbox


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="reviewpilot", description="AI pull-request reviewer.")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("review")
    r.add_argument("--repo", type=Path, default=Path("."))
    r.add_argument("--base", default="main")
    r.add_argument("--head", default="HEAD")
    r.add_argument("--pr", help="owner/repo#number or a pull request URL")
    r.add_argument("--provider", choices=["auto", "anthropic", "gemini", "static"])
    r.add_argument("--sandbox", choices=["docker", "local"])
    r.add_argument("--json", action="store_true", help="print the full result as JSON")
    r.add_argument("--out", type=Path, help="also write the Markdown review to this file")
    r.add_argument("--post", action="store_true", help="post the review to the pull request")
    r.add_argument("--yes", action="store_true", help="post without the confirmation prompt")

    b = sub.add_parser("bench")
    b.add_argument("--provider", choices=["auto", "anthropic", "gemini", "static"])
    b.add_argument("--sandbox", choices=["docker", "local"])
    b.add_argument("--case", action="append", help="run only these case ids")
    b.add_argument("--repeat", type=int, default=1, help="run every case N times (LLMs vary)")

    sub.add_parser("sandbox-build")
    sub.add_parser("mcp")

    args = p.parse_args(argv)
    return {"review": cmd_review, "bench": cmd_bench, "sandbox-build": cmd_build, "mcp": cmd_mcp}[
        args.command
    ](args) or 0


def cmd_review(args) -> int:
    from reviewpilot import sources
    from reviewpilot.agent import Budget, run_review
    from reviewpilot.report import comment_body, to_markdown
    from reviewpilot.static_review import static_review

    settings = get_settings()
    provider = make_provider(settings, args.provider)
    sandbox = make_sandbox(settings, args.sandbox)
    gh = pr = None
    if args.pr:
        token = settings.github_token.get_secret_value() if settings.github_token else None
        gh = sources.GitHub(sources.github_token(token))
        pr = gh.pull_request(*sources.parse_pr_ref(args.pr))
        ws = gh.workspace(pr)
    else:
        ws = sources.local_workspace(args.repo.resolve(), args.base, args.head)
    try:
        if not ws.diff.files:
            print("No changes to review.")
            return 0
        if provider is None:
            result = static_review(ws, sandbox)
        else:
            budget = Budget(settings.max_turns, settings.max_tool_calls, settings.max_seconds)
            result = run_review(ws, provider, sandbox, budget, settings.min_confidence)
        markdown = to_markdown(result)
        if args.json:
            print(json.dumps(_as_dict(result), indent=2, default=str))
        else:
            print(markdown)
        if args.out:
            args.out.write_text(markdown, "utf-8")
        if args.post:
            if pr is None:
                print("--post needs --pr", file=sys.stderr)
                return 2
            inline, _body_only = sources.inline_comments(
                result.review.findings, ws.diff, comment_body
            )
            # Human approval: nothing is posted unless a person confirms.
            if not args.yes:
                if not sys.stdin.isatty():
                    print("Refusing to post without confirmation (use --yes).", file=sys.stderr)
                    return 2
                answer = input(
                    f"\nPost this review with {len(inline)} inline comment(s) to {args.pr}? [y/N] "
                )
                if answer.strip().lower() not in ("y", "yes"):
                    print("Not posted.")
                    return 0
            url = gh.post_review(pr, markdown, inline)
            print(f"Posted: {url}")
    finally:
        sources.cleanup(ws)
    return 0


def _as_dict(result) -> dict:
    from dataclasses import asdict

    data = asdict(result)
    data["review"] = result.review.model_dump()
    data["rejected"] = [
        {"finding": r.finding.model_dump(), "reason": r.reason} for r in result.rejected
    ]
    return data


def cmd_bench(args) -> int:
    from reviewpilot.bench import run_bench

    return run_bench(args.provider, args.sandbox, args.case, args.repeat)


def cmd_build(args) -> int:
    from reviewpilot.sandbox import build_image

    build_image(get_settings().sandbox_image)
    print("Sandbox image built.")
    return 0


def cmd_mcp(args) -> int:
    from reviewpilot.mcp_server import server

    server.run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
