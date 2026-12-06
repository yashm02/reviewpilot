# ReviewPilot

An AI code reviewer built as a tool-calling agent, with two modes:

- **Pull-request review.** It reads the diff, opens the surrounding code, searches for callers, and runs the tests and linters in a locked-down Docker sandbox. It then reports findings pinned to changed lines. A person confirms before anything is posted to GitHub, and it only ever posts a COMMENT.
- **Project audit.** For a new website or app, or a client's code: it maps the whole project, runs automated checks (linters, tests, a secret scan, known-vulnerable dependencies, the live site's security headers), writes down what the project is for, then reviews it area by area, riskiest first. The report says honestly what was and wasn't reviewed.

Every AI finding is checked before anyone sees it:
- **Pull requests:** the finding must be on a line the PR changed.
- **Audits:** the finding must quote the exact code it is about, and the quote must be in that file.

Works with Claude or Gemini, for Python and JavaScript/TypeScript (other languages get the AI review, secret scan and dependency check). It runs from the command line, as a GitHub Action, or as an MCP server, and produces a client-ready HTML report.

## Results

Two benchmarks, each compared with a no-AI baseline (linters + tests + automated checks). The AI numbers below come from Gemini 3.x Flash models on the free tier; LLM output varies between runs, so runs are repeated. Claude has not been benchmarked yet.

### Project audits: 15 known vulnerabilities per project

| Project | No-AI checks | ReviewPilot, per run (3 runs) | Found in at least one of 3 runs |
|---|---|---|---|
| **DVNA**: Damn Vulnerable NodeJS Application (third-party, held out; answer key from its own solution guide) | 1/15 | 8, 10, 5 | **13/15** |
| **PlantShop** (`bench/js_app`) with 15 planted issues | 3/15 | 8, 8, 6 | **11/15** |
| PlantShop without planted issues (noise check) | 0 findings | 1, 1, 0 findings | All were the same real design issue (in-memory sessions never expire) |

What the numbers say:
- The AI reliably finds **dangerous code that is present**: SQL built from strings, `eval`, unescaped template output, path traversal.
- It often misses **protections that are absent**: missing cookie flags, a missing permission check, a missing lower bound in validation.
- Runs vary a lot, and the union of runs is much better than any single run. `--passes N` reviews each area N times and combines the verified findings: more recall, at N times the cost.
- On DVNA it also reported real vulnerabilities that are not in the answer key: a Markdown XSS, a file inclusion through a route parameter, and an `innerHTML` XSS.

Details: [`bench/results/audit-gemini-3-runs.md`](bench/results/audit-gemini-3-runs.md) and [`audit-baseline-static.md`](bench/results/audit-baseline-static.md).

### Pull-request reviews: 26 PRs, one planted bug each or a clean change

| Reviewer | Python: 14 bugs / 4 clean | JavaScript: 6 bugs / 2 clean |
|---|---|---|
| Linters + tests, no AI | 50% found, 0% false alarms | 17% found (only via a failing test), 0% false alarms |
| ReviewPilot (Gemini Flash, 3 runs) | 86% in the run with no outages (12/14); 94% of completed reviews; 0% false alarms | not yet measured |

14 of the 54 Python AI reviews failed because of free-tier Gemini outages. They are reported as errors, not hidden. Details: [`bench/results/gemini-3-runs.md`](bench/results/gemini-3-runs.md).

## How it works

```
PULL REQUEST                                      PROJECT AUDIT
diff + new code (no .git)                         inventory: files, languages, frameworks, risk per file
owner's REVIEWPILOT.md from the BASE branch       automated checks: linters, tests (sandbox), secret scan,
        │                                           vulnerable dependencies (OSV), live-site headers
        ▼                                                 │
agent loop: model turn → tool calls → results ...         ▼
  tools: diff, read, search, lint, test (sandbox)   overview agent: what is this project, what matters
  limits: turns, tool calls, seconds; reminders     area agents (riskiest first, ~400 lines each):
        │                                             read, search, report with quoted evidence
        ▼                                                 │
verify: on a changed line, confident, no dupes            ▼
        │                                         verify: the quote must be in the file (line corrected);
        ▼                                           merge all sources, de-duplicate, sort, cap
Markdown → (you confirm) → GitHub COMMENT review  Markdown / HTML report with honest coverage
```

| Piece | Choice and reason |
|---|---|
| Agent loop | Written by hand and shared by both modes: budgets, reminders and error handling are visible and tested, and it behaves the same with Claude and Gemini |
| Sandbox | Docker with no network, 1 GB / 1 CPU / 256 processes, non-root, no capabilities, a copy of the code. Dependencies are installed in a separate step that has network access but runs no project code (`npm ci --ignore-scripts`, wheels only) |
| Verification | The model's findings are claims; code checks them (changed lines for PRs, quoted evidence for audits) |
| Safety | Repository text is untrusted (prompt injection); owner instructions come from the base branch; human confirmation before posting; secrets masked in reports; HTML report escapes all project content |
| Providers | Claude (`claude-opus-5-5`, strict tools) or Gemini (function calling, model fallback, a circuit breaker shared across conversations, daily-quota detection) |

The full explanation, design decisions, lessons learned and a self-test are in [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md). Running audits for clients: [`docs/SERVICE.md`](docs/SERVICE.md).

## Quick start

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/) and Docker.

```bash
git clone <this repo> && cd reviewpilot
uv sync
cp .env.example .env          # add ANTHROPIC_API_KEY or GEMINI_API_KEY
uv run reviewpilot sandbox-build

# Audit a whole project (and its live site)
uv run reviewpilot audit ./my-site --url https://my-site.example --out audit.md --html audit.html
uv run reviewpilot audit --github owner/repo --html audit.html

# Review a local branch against main
uv run reviewpilot review --repo /path/to/repo --base main --head my-branch

# Review a GitHub pull request (token from GITHUB_TOKEN or `gh auth login`)
uv run reviewpilot review --pr owner/repo#12 --post     # shows the review, asks before posting

# Benchmarks
uv run reviewpilot bench --provider static              # PR benchmark, no-AI baseline
uv run reviewpilot bench --repeat 3                     # PR benchmark, the agent
uv run reviewpilot bench-audit --repeat 3               # audit benchmark (PlantShop + DVNA)
```

Without an API key, `--provider auto` falls back to the no-AI reviewer (checks only).

Useful audit options: `--max-areas N` (cost cap, default 10), `--passes N` (more recall), `--no-tests`, `--no-deps`, `--client "Name"` (shown on the HTML report), `--json`.

## Tell it what matters: REVIEWPILOT.md

Put a `REVIEWPILOT.md` at the root of your repository: what the project is for, what matters most, your conventions (see [`examples/REVIEWPILOT.md`](examples/REVIEWPILOT.md)). Reviews and audits read it first. For pull requests the copy on the **base** branch is used, so a PR cannot change the rules it is reviewed against.

## GitHub Action

Copy [`examples/review-pull-requests.yml`](examples/review-pull-requests.yml) into another repository's `.github/workflows/` and add `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` as a repository secret. Every pull request then gets a ReviewPilot COMMENT review.

## MCP server

```bash
uv run reviewpilot mcp
```

Exposes `review_changes`, `audit_project`, `get_changes`, `read_file`, `search_code` and `run_checks` over stdio, so Claude Desktop, Claude Code or an IDE assistant can request a review or an audit, or use the sandboxed tools directly:

```json
{"mcpServers": {"reviewpilot": {"command": "uv", "args": ["--directory", "/path/to/reviewpilot", "run", "reviewpilot", "mcp"]}}}
```

## Configuration

Environment variables (or `.env`), prefix `REVIEWPILOT_`: `PROVIDER` (`auto`, `anthropic`, `gemini`, `static`), `ANTHROPIC_MODEL`, `ANTHROPIC_EFFORT`, `GEMINI_MODELS`, `SANDBOX` (`docker`, `local`), `SANDBOX_IMAGE`, `MAX_TURNS`, `MAX_TOOL_CALLS`, `MAX_SECONDS`, `MIN_CONFIDENCE`. Keys: `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `GITHUB_TOKEN`. See [`.env.example`](.env.example).

**Client code:** on Gemini's free tier, Google may use requests to improve its products. Use a paid API tier for any code that isn't yours. See [`docs/SERVICE.md`](docs/SERVICE.md).

## Development

```bash
uv run pytest        # 45 tests: no network, no API key, no Docker needed
uv run ruff check . && uv run ruff format --check src tests
```

Dependencies are declared in `pyproject.toml` and pinned in `uv.lock`; `requirements.txt` and `requirements-dev.txt` are exported for pip users. CI runs lint, the tests, and both no-AI baseline benchmarks in the Docker sandbox.

## Limitations

- Linters and test runs cover Python and JavaScript/TypeScript only.
- The benchmarks are small. PlantShop and the Python app were written by the author; DVNA is the independent check.
- Results vary between runs, and the AI misses absent protections more than present dangers.
- Free-tier Gemini is often overloaded or out of quota. Errors are reported, not hidden.
- Tests that need external services (databases, payment APIs) may not run in the sandbox.
- A container shares the host kernel, so it is not a perfect boundary for hostile code.
- An audit cannot prove that there are no bugs.

## Layout

```
src/reviewpilot/   agent (loop), audit, inventory, checks, sandbox, tools, providers, verify,
                   secrets_scan, deps_audit, site_check, report, report_html, sources, diff,
                   workspace, static_review, bench, mcp_server, config, cli
bench/             sample_app/ (Python), js_app/ (PlantShop, Node.js), third_party/dvna/,
                   cases/ (PR benchmark), audit/ (audit benchmark), results/
docs/              HOW_IT_WORKS.md, SERVICE.md
examples/          GitHub Action, REVIEWPILOT.md
tests/             test_reviewpilot.py, test_audit.py
```
