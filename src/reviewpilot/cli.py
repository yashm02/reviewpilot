"""Command line: `uv run reviewpilot <command>`.

review --repo PATH --base main          review local changes (base...HEAD)
review --pr owner/repo#12 [--post]      review a GitHub pull request; --post asks
                                        you to confirm, then posts inline comments
audit PATH [--url URL]                  audit a whole project (and its live site)
audit --github owner/repo[@ref]         audit a GitHub repository
bench [--provider P] [--case ID]        run the seeded-bug benchmark
sandbox-build                           build the Docker image checks run in
mcp                                     start the MCP server (stdio)
"""

import argparse
import json
import sys
from pathlib import Path

from reviewpilot.config import get_settings, make_provider, make_sandbox, provider_factory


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

    a = sub.add_parser("audit", help="audit a whole project, not a diff")
    a.add_argument("path", nargs="?", type=Path, help="project folder (default: current folder)")
    a.add_argument("--github", help="audit a GitHub repository: owner/repo or owner/repo@ref")
    a.add_argument("--url", help="also check the live website at this URL")
    a.add_argument("--provider", choices=["auto", "anthropic", "gemini", "static"])
    a.add_argument("--sandbox", choices=["docker", "local"])
    a.add_argument("--max-areas", type=int, default=10, help="most areas the AI reviews (cost cap)")
    a.add_argument(
        "--passes", type=int, default=1,
        help="independent AI reviews per area, combined (more recall, more cost)",
    )  # fmt: skip
    a.add_argument("--no-deps", action="store_true", help="skip the vulnerable-dependency check")
    a.add_argument("--no-tests", action="store_true", help="do not run the project's tests")
    a.add_argument("--out", type=Path, help="also write the Markdown report to this file")
    a.add_argument("--html", type=Path, help="also write a client-ready HTML report here")
    a.add_argument("--client", default="", help="client name shown on the HTML report")
    a.add_argument("--json", action="store_true", help="print the full result as JSON")

    b = sub.add_parser("bench")
    b.add_argument("--provider", choices=["auto", "anthropic", "gemini", "static"])
    b.add_argument("--sandbox", choices=["docker", "local"])
    b.add_argument("--case", action="append", help="run only these case ids")
    b.add_argument("--repeat", type=int, default=1, help="run every case N times (LLMs vary)")
    ba = sub.add_parser("bench-audit", help="audit the planted-issue benchmark project")
    ba.add_argument("--provider", choices=["auto", "anthropic", "gemini", "static"])
    ba.add_argument("--sandbox", choices=["docker", "local"])
    ba.add_argument("--repeat", type=int, default=1)
    ba.add_argument("--passes", type=int, default=1)
    ba.add_argument("--case", action="append", help="run only these case ids")

    sub.add_parser("sandbox-build")
    sub.add_parser("mcp")

    args = p.parse_args(argv)
    commands = {
        "review": cmd_review, "audit": cmd_audit, "bench": cmd_bench,
        "bench-audit": cmd_bench_audit, "sandbox-build": cmd_build, "mcp": cmd_mcp,
    }  # fmt: skip
    return commands[args.command](args) or 0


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
        sandbox.close()
    return 0


def cmd_audit(args) -> int:
    from reviewpilot import sources
    from reviewpilot.audit import AuditOptions, run_audit
    from reviewpilot.report import audit_markdown

    settings = get_settings()
    new_provider = provider_factory(settings, args.provider)
    sandbox = make_sandbox(settings, args.sandbox)
    ws = None
    if args.github:
        repo_ref, _, ref = args.github.partition("@")
        owner, _, repo = repo_ref.partition("/")
        token = settings.github_token.get_secret_value() if settings.github_token else None
        ws = sources.GitHub(sources.github_token(token)).snapshot(owner, repo, ref)
        root = ws.root
    else:
        root = (args.path or Path(".")).resolve()
        if not root.is_dir():
            print(f"not a folder: {root}", file=sys.stderr)
            return 2
    options = AuditOptions(
        max_areas=args.max_areas, passes=args.passes, min_confidence=settings.min_confidence,
        check_dependencies=not args.no_deps, run_tests=not args.no_tests, url=args.url,
    )  # fmt: skip
    try:
        result = run_audit(root, new_provider, sandbox, options, log=_stderr)
        if ws is not None:
            result.project = args.github
        markdown = audit_markdown(result)
        if args.json:
            print(json.dumps(_audit_dict(result), indent=2, default=str))
        else:
            print(markdown)
        if args.out:
            args.out.write_text(markdown, "utf-8")
            _stderr(f"Report written to {args.out}")
        if args.html:
            from reviewpilot.report_html import audit_html

            args.html.write_text(audit_html(result, prepared_for=args.client), "utf-8")
            _stderr(f"HTML report written to {args.html}")
    finally:
        if ws is not None:
            sources.cleanup(ws)
        sandbox.close()
    return 0


def _stderr(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


COVERAGE_KEYS = ("files_reviewed", "files", "lines_reviewed", "lines")


def _audit_dict(result) -> dict:
    return {
        "project": result.project,
        "provider": result.provider,
        "model": result.model,
        "seconds": result.seconds,
        "usage": result.usage,
        "coverage": dict(zip(COVERAGE_KEYS, result.coverage, strict=True)),
        "overview": result.overview.model_dump() if result.overview else None,
        "findings": [f.model_dump() for f in result.findings],
        "rejected": [
            {"finding": r.finding.model_dump(), "reason": r.reason} for r in result.rejected
        ],
        "areas": [
            {
                "area": r.area.name,
                "status": r.status,
                "message": r.message,
                "findings": r.findings,
                "turns": r.turns,
                "tool_calls": r.tool_calls,
            }
            for r in result.area_results
        ],
        "tests": result.tests.short() if result.tests else None,
        "notes": result.notes,
    }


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


def cmd_bench_audit(args) -> int:
    from reviewpilot.bench import run_audit_bench

    return run_audit_bench(args.provider, args.sandbox, args.repeat, args.case, args.passes)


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
