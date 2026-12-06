"""Tests for ReviewPilot. No network, no LLM, no Docker: the agent is driven by
scripted turns and checks run in the local sandbox on a tiny repo."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from reviewpilot import checks, sources
from reviewpilot.agent import Budget, build_task, run_review
from reviewpilot.bench import build_repo, load_cases, score_case
from reviewpilot.diff import parse_diff
from reviewpilot.models import Finding
from reviewpilot.providers import AnthropicAgent, GeminiAgent, ScriptedAgent, ToolCall, Turn
from reviewpilot.report import to_markdown
from reviewpilot.sandbox import LocalSandbox
from reviewpilot.tools import ALL_TOOL_SETS, TOOLS, execute
from reviewpilot.verify import verify_findings
from reviewpilot.workspace import WorkspaceError

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]

BASE = """def total(prices):
    return sum(prices)


def average(prices):
    if not prices:
        return 0
    return total(prices) / len(prices)
"""
HEAD = """def total(prices):
    return sum(prices)


def average(prices):
    return total(prices) / len(prices)
"""
TEST = """from calc import average


def test_average():
    assert average([2, 4]) == 3
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    r.mkdir()
    (r / "calc.py").write_text(BASE)
    (r / "test_calc.py").write_text(TEST)
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    subprocess.run([*GIT, "-C", str(r), "add", "-A"], check=True)
    subprocess.run([*GIT, "-C", str(r), "commit", "-qm", "base"], check=True)
    subprocess.run([*GIT, "-C", str(r), "checkout", "-qb", "pr"], check=True)
    (r / "calc.py").write_text(HEAD)
    subprocess.run([*GIT, "-C", str(r), "commit", "-qam", "Simplify average"], check=True)
    return r


@pytest.fixture
def ws(repo):
    w = sources.local_workspace(repo, "main", "pr")
    yield w
    sources.cleanup(w)


def finding(**kw) -> Finding:
    base = {
        "path": "calc.py", "line": 6, "severity": "high", "category": "bug",
        "title": "Empty list crashes", "explanation": "ZeroDivisionError when prices is empty.",
        "suggestion": "if not prices:\n    return 0", "confidence": 0.9,
    }  # fmt: skip
    base.update(kw)
    return Finding(**base)


# ------------------------------------------------------------------ diff & workspace


def test_local_workspace_has_diff_and_head_code(ws):
    assert ws.diff.paths == ["calc.py"]
    assert ws.title == "Simplify average"
    assert "if not prices" not in (ws.root / "calc.py").read_text()  # head version
    assert not (ws.root / ".git").exists()  # history is not exposed to the agent


def test_near_change_uses_new_line_numbers(ws):
    assert ws.diff.near_change("calc.py", 6)
    assert not ws.diff.near_change("calc.py", 1, tolerance=0)
    assert not ws.diff.near_change("other.py", 6)


def test_workspace_refuses_paths_outside_the_repo(ws):
    with pytest.raises(WorkspaceError):
        ws.read_file("../../etc/passwd")
    out, is_error = execute(SimpleNamespace(workspace=ws, sandbox=None), "read_file",
                            {"path": "../secret", "start_line": 1, "end_line": 5})  # fmt: skip
    assert is_error and "outside" in out


def test_read_file_and_search(ws):
    assert "    5  def average(prices):" in ws.read_file("calc.py", 1, 10)
    assert "calc.py:6:" in ws.search(r"/ len\(")


# ------------------------------------------------------------------ checks in the sandbox


def test_tests_run_in_the_sandbox_and_fail_on_the_bug(repo):
    # The PR removed the empty-list guard; the existing test still passes...
    result = LocalSandbox().run(repo, checks.test_command())
    summary = checks.parse_tests(result)
    assert summary.passed == 1 and summary.failed == 0
    # ...and the sandbox works on a copy: the repo is untouched by the run.
    assert not (repo / ".pytest_cache").exists()


def test_linter_output_is_parsed(tmp_path):
    (tmp_path / "bad.py").write_text("def f(x=[]):\n    return eval(x)\n")
    issues = checks.parse_lint(LocalSandbox().run(tmp_path, checks.lint_command([])))
    codes = {i.code for i in issues}
    assert {"B006", "S307"} <= codes
    assert all(i.path == "bad.py" for i in issues)


# ------------------------------------------------------------------ verification


def test_verify_keeps_good_findings_and_explains_rejections(ws):
    kept, rejected = verify_findings(
        [
            finding(),
            finding(path="test_calc.py", line=4),  # file not changed
            finding(line=1),  # not near the change
            finding(confidence=0.2),  # too unsure
            finding(line=7),  # duplicate of the first
        ],
        ws.diff,
    )
    assert len(kept) == 1
    reasons = " | ".join(r.reason for r in rejected)
    assert "not changed" in reasons and "not part of the change" in reasons
    assert "confidence" in reasons and "duplicate" in reasons


# ------------------------------------------------------------------ the agent loop


def submit(findings, verdict="request_changes"):
    args = {"summary": "Removes the empty-list guard.", "verdict": verdict,
            "findings": [f.model_dump() for f in findings]}  # fmt: skip
    return Turn("", [ToolCall("s", "submit_review", args)])


def test_agent_runs_tools_then_submits_a_verified_review(ws):
    provider = ScriptedAgent(
        [
            Turn(
                "",
                [
                    ToolCall("1", "get_diff", {"path": ""}),
                    ToolCall("2", "run_tests", {"target": ""}),
                ],
            ),
            submit([finding(), finding(path="nope.py")]),
        ]
    )
    result = run_review(ws, provider, LocalSandbox())
    assert result.status == "completed"
    assert [s.tool for s in result.steps] == ["get_diff", "run_tests"]
    assert len(provider.results_seen) == 2 and "1 passed" in provider.results_seen[1][1]
    assert len(result.review.findings) == 1 and len(result.rejected) == 1
    assert "Empty list crashes" in to_markdown(result)


def test_agent_reminds_once_then_gives_up(ws):
    provider = ScriptedAgent([Turn("I think it is fine.", []), Turn("Still fine.", [])])
    result = run_review(ws, provider, LocalSandbox())
    assert result.status == "incomplete"
    assert len(provider.user_messages) == 1 and "submit_review" in provider.user_messages[0]


def test_tool_errors_go_back_to_the_model(ws):
    provider = ScriptedAgent(
        [
            Turn(
                "",
                [
                    ToolCall(
                        "1", "read_file", {"path": "missing.py", "start_line": 1, "end_line": 9}
                    )
                ],
            ),
            submit([]),
        ]
    )
    result = run_review(ws, provider, LocalSandbox())
    _call, output, is_error = provider.results_seen[0]
    assert is_error and "no such file" in output
    assert result.status == "completed"


def test_invalid_review_is_returned_for_correction(ws):
    bad = Turn(
        "", [ToolCall("s", "submit_review", {"summary": "x", "verdict": "maybe", "findings": []})]
    )
    provider = ScriptedAgent([bad, submit([finding()])])
    result = run_review(ws, provider, LocalSandbox())
    assert provider.results_seen[0][2] is True  # the error went back to the model
    assert result.status == "completed" and result.turns == 2


def test_turn_budget_stops_a_looping_agent(ws):
    looping = [Turn("", [ToolCall(str(i), "list_changed_files", {})]) for i in range(10)]
    result = run_review(ws, ScriptedAgent(looping), LocalSandbox(), Budget(max_turns=3))
    assert result.status == "incomplete" and "turn budget" in result.message
    assert len(result.steps) == 3


def test_task_includes_pr_text_and_diff(ws):
    task = build_task(ws)
    assert "Simplify average" in task and "-    if not prices:" in task


def test_every_tool_schema_is_strict():
    def check(schema):
        if schema.get("type") == "object":
            assert schema["additionalProperties"] is False
            assert set(schema["required"]) == set(schema["properties"])
            for sub in schema["properties"].values():
                check(sub)
        if schema.get("type") == "array":
            check(schema["items"])

    for tools in ALL_TOOL_SETS:
        for tool in tools:
            check(tool.schema)


# ------------------------------------------------------------------ providers


def test_anthropic_agent_sends_strict_tools_and_returns_calls():
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return SimpleNamespace(
            stop_reason="tool_use",
            content=[
                SimpleNamespace(type="tool_use", id="tu1", name="get_diff", input={"path": ""})
            ],
            usage=SimpleNamespace(input_tokens=10, output_tokens=5),
        )

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    agent = AnthropicAgent(client=client)
    agent.start("sys", "task", TOOLS)
    turn = agent.next_turn()
    assert turn.calls[0].name == "get_diff" and turn.usage["input_tokens"] == 10
    assert all(t["strict"] for t in sent["tools"]) and sent["fallbacks"] == "default"
    agent.add_results([(turn.calls[0], "diff text", False)])
    last = sent["messages"][-1] if False else agent._messages[-1]
    assert last["content"][0] == {
        "type": "tool_result",
        "tool_use_id": "tu1",
        "content": "diff text",
        "is_error": False,
    }


def test_gemini_agent_falls_back_after_overload():
    from google.genai import errors, types

    calls = []

    def generate_content(model, contents, config):
        calls.append(model)
        if model == "busy":
            raise errors.ServerError(503, {"error": {"message": "overloaded"}})
        content = types.Content(
            role="model",
            parts=[
                types.Part(function_call=types.FunctionCall(name="get_diff", args={"path": ""}))
            ],
        )
        return SimpleNamespace(
            candidates=[SimpleNamespace(content=content)],
            function_calls=[content.parts[0].function_call],
            usage_metadata=None,
        )

    fake = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    agent = GeminiAgent(["busy", "ok"], api_key="x", sleep=lambda s: None, client=fake)
    agent.start("sys", "task", TOOLS)
    turn = agent.next_turn()
    assert calls == ["busy", "busy", "ok"]  # one retry, then the fallback model
    assert turn.calls[0].name == "get_diff" and agent.model == "ok"


# ------------------------------------------------------------------ GitHub


def test_github_pr_flow_with_a_fake_server(tmp_path):
    import io
    import tarfile

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        data = HEAD.encode()
        info = tarfile.TarInfo("o-r-abc123/calc.py")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    diff_text = (
        "--- a/calc.py\n+++ b/calc.py\n@@ -5,4 +5,2 @@\n def average(prices):\n"
        "-    if not prices:\n-        return 0\n     return total(prices) / len(prices)\n"
    )
    posted = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            posted.update(json.loads(request.content))
            return httpx.Response(200, json={"html_url": "https://github.com/o/r/pull/7#review"})
        if "tarball" in request.url.path:
            return httpx.Response(200, content=buf.getvalue())
        if request.headers.get("accept") == "application/vnd.github.diff":
            return httpx.Response(200, text=diff_text)
        return httpx.Response(
            200, json={"head": {"sha": "abc123"}, "title": "Simplify", "body": "b"}
        )

    gh = sources.GitHub(
        None,
        client=httpx.Client(
            base_url="https://api.github.com", transport=httpx.MockTransport(handler)
        ),
    )
    pr = gh.pull_request(*sources.parse_pr_ref("o/r#7"))
    ws = gh.workspace(pr)
    try:
        assert (ws.root / "calc.py").read_text() == HEAD and ws.diff.paths == ["calc.py"]
        inline, body_only = sources.inline_comments(
            [finding(), finding(line=9)], ws.diff, lambda f: f.title
        )
        assert len(inline) == 1 and len(body_only) == 1  # line 9 is outside the diff hunk
        assert gh.post_review(pr, "body", inline).endswith("#review")
        assert posted["event"] == "COMMENT" and posted["comments"][0]["line"] == 6
    finally:
        sources.cleanup(ws)


def test_parse_pr_ref():
    assert sources.parse_pr_ref("octo/app#12") == ("octo", "app", 12)
    assert sources.parse_pr_ref("https://github.com/octo/app/pull/12") == ("octo", "app", 12)
    with pytest.raises(ValueError):
        sources.parse_pr_ref("not a pr")


# ------------------------------------------------------------------ benchmark


def test_every_benchmark_case_builds_and_has_a_locatable_bug():
    cases = load_cases()
    assert len(cases) >= 18
    for case in cases:
        repo, line = build_repo(case)
        try:
            assert (line is None) == ("expect" not in case)
        finally:
            import shutil

            shutil.rmtree(repo.parent, ignore_errors=True)


def test_scoring_matches_within_three_lines():
    case = {"expect": {"file": "a.py"}}
    assert score_case(case, 10, [finding(path="a.py", line=12)])["found"]
    assert not score_case(case, 10, [finding(path="a.py", line=20)])["found"]
    clean = score_case({}, None, [finding(severity="low")])
    assert clean["false_alarm"] is False


def test_diff_parser_handles_added_files():
    d = parse_diff("--- /dev/null\n+++ b/new.py\n@@ -0,0 +1,2 @@\n+a = 1\n+b = 2\n")
    assert d.files["new.py"].is_added and d.files["new.py"].added_lines == {1, 2}


def test_budget_warning_is_sent_before_the_last_turns(ws):
    looping = [Turn("", [ToolCall(str(i), "list_changed_files", {})]) for i in range(3)]
    provider = ScriptedAgent([*looping, submit([finding()])])
    result = run_review(ws, provider, LocalSandbox(), Budget(max_turns=4))
    assert result.status == "completed"
    assert any("turn(s) left" in m for m in provider.user_messages)


def test_mcp_server_exposes_the_tools_and_they_work(repo):
    import asyncio

    from reviewpilot.mcp_server import get_changes, search_code, server

    names = {t.name for t in asyncio.run(server.list_tools())}
    assert {"review_changes", "get_changes", "read_file", "search_code", "run_checks"} <= names
    assert "calc.py (modified" in get_changes(str(repo), base="main", head="pr")
    assert "calc.py:6:" in search_code(str(repo), r"/ len\(", head="pr")
