# ReviewPilot

An AI code-review agent for pull requests. It reads the diff, opens the surrounding code, searches for callers, and runs the tests and the linter in a locked-down Docker sandbox. Only after that does it report findings: each one is pinned to a changed line, explains the problem and suggests a fix. Findings are checked against the diff before anyone sees them. A person confirms before anything is posted, and the review is posted as a COMMENT (ReviewPilot never approves or blocks a merge).

Works with Claude or Gemini, and runs from the command line, as a GitHub Action, or as an MCP server.

## Results

Seeded-bug benchmark: a small shop backend with 18 pull requests, 14 with one planted bug each (SQL injection, float money rounding, a removed validation, an off-by-one, a broken lookup caused by a change in another function, …) and 4 correct changes.

| Reviewer | Bugs found (recall) | False alarms on clean PRs | Median time |
|---|---|---|---|
| Linter + tests, no AI (baseline) | 50% (7/14) | 50% (2/4) | 0.5 s |
| ReviewPilot (Gemini flash, 3 runs) | 86% in the run with no outages (12/14); 94% of all completed reviews (30/32) | 0% (0 of 8 completed) | 33 s |

14 of the 54 agent reviews failed because the free-tier Gemini API was down (most of run 3); they are reported as errors, and counting them as misses gives 71%. Run details: [`bench/results/gemini-3-runs.md`](bench/results/gemini-3-runs.md).

The baseline catches syntax-level patterns (`eval`, bare `except`, mutable defaults) and misses semantic bugs. Its false alarms come from the security rule against `assert`, which fires on every test file. Full per-case results: [`bench/results/latest.md`](bench/results/latest.md). LLM results vary between runs, so the agent is measured over several repeats.

## How it works

```
PR (local branch or GitHub)
  → new code in a temp folder (no .git) + parsed diff
  → agent loop: model turn → tool calls → results → … → submit_review
       tools: list_changed_files · get_diff · read_file · search_code · run_linter · run_tests
       limits: 14 turns / 30 tool calls / 600 s, budget warning, one reminder
  → verify findings: changed file, near a changed line, confidence ≥ 0.5, no duplicates, max 10
  → Markdown review → (you confirm) → GitHub review with inline comments
```

| Piece | Choice and reason |
|---|---|
| Agent loop | Written by hand: budgets, error handling and logging are visible and tested, and it behaves the same with Claude and Gemini |
| Tools | Strict JSON schemas; paths confined to the repository; outputs capped; tool errors returned to the model |
| Sandbox | Docker with `--network none`, 1 GB / 1 CPU / 256 processes, non-root, all capabilities dropped, a copy of the code |
| Verification | The model's findings are claims; code checks them against the diff |
| Safety | Repository text treated as untrusted (prompt injection), human confirmation before posting, COMMENT-only reviews |
| Providers | Claude (`claude-opus-5-5`, strict tools) or Gemini (function calling, model fallback with a circuit breaker) |

The full explanation, design decisions and a self-test are in [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md).

## Quick start

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/) and Docker.

```bash
git clone <this repo> && cd reviewpilot
uv sync
cp .env.example .env          # add ANTHROPIC_API_KEY or GEMINI_API_KEY
uv run reviewpilot sandbox-build

# Review a local branch against main
uv run reviewpilot review --repo /path/to/repo --base main --head my-branch

# Review a GitHub pull request (token from GITHUB_TOKEN or `gh auth login`)
uv run reviewpilot review --pr owner/repo#12
uv run reviewpilot review --pr owner/repo#12 --post     # shows the review, asks before posting

# Benchmark
uv run reviewpilot bench --provider static              # no-AI baseline
uv run reviewpilot bench --repeat 3                     # the agent, 3 runs per case
```

Without an API key, `--provider auto` falls back to the no-AI baseline reviewer.

Repositories with third-party dependencies need a sandbox image that includes them (the sandbox has no network): build one from `src/reviewpilot/sandbox.Dockerfile` and pass `--sandbox-image`.

## GitHub Action

Copy [`examples/review-pull-requests.yml`](examples/review-pull-requests.yml) into another repository's `.github/workflows/` and add `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` as a repository secret. Every pull request then gets a ReviewPilot COMMENT review.

## MCP server

```bash
uv run reviewpilot mcp
```

Exposes `review_changes`, `get_changes`, `read_file`, `search_code` and `run_checks` over stdio, so Claude Desktop, Claude Code or an IDE assistant can request a full review or use the sandboxed tools directly. Example client configuration:

```json
{"mcpServers": {"reviewpilot": {"command": "uv", "args": ["--directory", "/path/to/reviewpilot", "run", "reviewpilot", "mcp"]}}}
```

## Configuration

Environment variables (or `.env`), prefix `REVIEWPILOT_`: `PROVIDER` (`auto`, `anthropic`, `gemini`, `static`), `ANTHROPIC_MODEL`, `ANTHROPIC_EFFORT`, `GEMINI_MODELS`, `SANDBOX` (`docker`, `local`), `SANDBOX_IMAGE`, `MAX_TURNS`, `MAX_TOOL_CALLS`, `MAX_SECONDS`, `MIN_CONFIDENCE`. Keys: `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `GITHUB_TOKEN`. See [`.env.example`](.env.example).

## Development

```bash
uv run pytest        # 23 tests: no network, no API key, no Docker needed
uv run ruff check .
```

Dependencies are declared in `pyproject.toml` and pinned in `uv.lock`; `requirements.txt` and `requirements-dev.txt` are exported for pip users. CI runs lint, the tests, and the baseline benchmark in the Docker sandbox.

## Limitations

Python repositories only; a small hand-written benchmark (18 cases, one app, bugs written by the author); results vary between runs; free-tier Gemini is often overloaded (errors are reported, not hidden); a container shares the host kernel, so it is not a perfect boundary for hostile code.

## Layout

```
src/reviewpilot/   diff, sources, workspace, sandbox, checks, tools, providers, agent, verify,
                   static_review, report, bench, mcp_server, config, cli
bench/             sample_app/, cases/bugs.yaml, results/
docs/              HOW_IT_WORKS.md
tests/             test_reviewpilot.py
```
