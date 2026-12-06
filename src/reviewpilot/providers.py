"""LLM providers for the agent loop, behind one small interface.

The loop only needs four things from a provider: start a conversation, get the
model's next turn (text and/or tool calls), send back tool results, and send a
plain follow-up message. Claude and Gemini format these very differently; each
adapter hides that, so the loop, budgets and verification are shared.

  AnthropicAgent — Claude via the official SDK (manual tool loop, strict tool
                   schemas, server-side refusal fallback).
  GeminiAgent    — Gemini function calling via google-genai, with a model list,
                   30 s timeout, rate-limit waits and a circuit breaker.
  ScriptedAgent  — replays a fixed list of turns. Used by tests; no network.
"""

import time
from dataclasses import dataclass, field
from typing import ClassVar, Protocol

from reviewpilot.tools import Tool


class AgentError(RuntimeError):
    """The provider could not continue (auth, network, quota, refusal...)."""


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class Turn:
    text: str
    calls: list[ToolCall]
    usage: dict = field(default_factory=dict)


class Provider(Protocol):
    name: str
    model: str

    def start(self, system: str, user: str, tools: list[Tool]) -> None: ...
    def next_turn(self) -> Turn: ...
    def add_results(
        self, results: list[tuple[ToolCall, str, bool]], note: str | None = None
    ) -> None: ...
    def add_user(self, text: str) -> None: ...


# --------------------------------------------------------------------- Claude


class AnthropicAgent:
    name = "anthropic"

    def __init__(self, model: str = "claude-opus-5-5", effort: str = "medium", client=None):
        import anthropic

        self.model = model
        self.effort = effort
        self._client = client or anthropic.Anthropic()
        self._messages: list = []
        self._system = ""
        self._tools: list = []

    def start(self, system: str, user: str, tools: list[Tool]) -> None:
        self._system = system
        self._tools = [
            {"name": t.name, "description": t.description, "input_schema": t.schema, "strict": True}
            for t in tools
        ]
        self._messages = [{"role": "user", "content": user}]

    def next_turn(self) -> Turn:
        import anthropic

        try:
            response = self._client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                system=self._system,
                tools=self._tools,
                messages=self._messages,
                output_config={"effort": self.effort},
            )
        except anthropic.AuthenticationError as e:
            raise AgentError("Anthropic: invalid or missing API key") from e
        except anthropic.RateLimitError as e:
            raise AgentError("Anthropic: rate limited after retries") from e
        except anthropic.APIStatusError as e:
            raise AgentError(f"Anthropic API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise AgentError("Anthropic: network error") from e

        if response.stop_reason == "refusal":
            raise AgentError("Anthropic: the model declined this request")
        # The whole assistant turn (thinking, text, tool calls) goes back unchanged.
        self._messages.append({"role": "assistant", "content": response.content})
        calls = [
            ToolCall(b.id, b.name, dict(b.input)) for b in response.content if b.type == "tool_use"
        ]
        text = " ".join(b.text for b in response.content if b.type == "text")
        usage = {
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens,
        }
        return Turn(text, calls, usage)

    def add_results(
        self, results: list[tuple[ToolCall, str, bool]], note: str | None = None
    ) -> None:
        # All results of one turn go back in ONE user message; a note from the
        # loop (such as a budget warning) rides along as a text block after them.
        content: list[dict] = [
            {"type": "tool_result", "tool_use_id": c.id, "content": out, "is_error": err}
            for c, out, err in results
        ]
        if note:
            content.append({"type": "text", "text": note})
        self._messages.append({"role": "user", "content": content})

    def add_user(self, text: str) -> None:
        self._messages.append({"role": "user", "content": text})


# --------------------------------------------------------------------- Gemini


class GeminiAgent:
    name = "gemini"
    TIMEOUT_MS = 60_000
    COOLDOWN_S = 300
    RATE_LIMIT_WAIT_S = 20
    DAILY_COOLDOWN_S = 3600
    MAX_TURN_S = 180  # give up on a turn after this long, however many retries are left
    _shared_cooling: ClassVar[dict[str, float]] = {}  # model -> time it may be tried again

    def __init__(self, models: list[str], api_key: str, client=None, sleep=time.sleep):
        if client is None:
            from google import genai
            from google.genai import types

            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(
                    timeout=self.TIMEOUT_MS, retry_options=types.HttpRetryOptions(attempts=1)
                ),
            )
        self._client = client
        self._sleep = sleep
        self.models = models
        self.model = models[0]
        self._pinned: str | None = None  # stay on one model once it works (thought signatures)
        # Circuit breaker, shared by every Gemini conversation in this process: an
        # audit starts a new conversation per area, and none of them should retry
        # a model that just failed or used up its daily quota.
        self._cooling = GeminiAgent._shared_cooling
        self._contents: list = []
        self._config = None

    def start(self, system: str, user: str, tools: list[Tool]) -> None:
        from google.genai import types

        declarations = [
            types.FunctionDeclaration(
                name=t.name, description=t.description, parameters_json_schema=t.schema
            )
            for t in tools
        ]
        self._config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=declarations)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        self._contents = [types.Content(role="user", parts=[types.Part(text=user)])]

    def _candidates(self) -> list[str]:
        """The model already in use first (its thought signatures are in the
        history), then the other healthy models as fallbacks."""
        now = time.monotonic()
        healthy = [m for m in self.models if self._cooling.get(m, 0) <= now]
        order = healthy or list(self.models)
        if self._pinned:
            order = [self._pinned] + [m for m in order if m != self._pinned]
        return order

    def next_turn(self) -> Turn:
        import httpx
        from google.genai import errors as genai_errors

        problems = []
        started = time.monotonic()
        for model in self._candidates():
            for attempt in range(3):
                if time.monotonic() - started > self.MAX_TURN_S:
                    problems.append(f"gave up after {self.MAX_TURN_S}s of retries")
                    raise AgentError("Gemini: no model answered. " + " | ".join(problems))
                try:
                    resp = self._client.models.generate_content(
                        model=model, contents=self._contents, config=self._config
                    )
                except (genai_errors.APIError, httpx.HTTPError) as e:
                    code = getattr(e, "code", None)
                    overloaded = isinstance(e, httpx.TimeoutException) or bool(code and code >= 500)
                    if code == 429 and "PerDay" in str(e):
                        # daily quota: waiting will not help today; skip this model
                        problems.append(f"{model}: daily quota used up")
                        self._cooling[model] = time.monotonic() + self.DAILY_COOLDOWN_S
                        break
                    if code == 429:  # per-minute quota: wait, then retry the same model
                        problems.append(f"{model}: rate limited")
                        self._sleep(self.RATE_LIMIT_WAIT_S)
                        continue
                    if overloaded and attempt == 0:  # transient overload: one short retry
                        self._sleep(5)
                        continue
                    problems.append(f"{model}: {type(e).__name__} {str(e)[:120]}")
                    if overloaded:
                        self._cooling[model] = time.monotonic() + self.COOLDOWN_S
                    break
                else:
                    return self._accept(model, resp)
        raise AgentError("Gemini: no model answered. " + " | ".join(problems))

    def _accept(self, model: str, resp) -> Turn:
        if not resp.candidates or resp.candidates[0].content is None:
            raise AgentError(f"Gemini ({model}): empty response")
        self._pinned = model
        self.model = model
        content = resp.candidates[0].content
        self._contents.append(content)  # keeps thought signatures for the next turn
        calls = [
            ToolCall(fc.id or f"{fc.name}-{i}", fc.name, dict(fc.args or {}))
            for i, fc in enumerate(resp.function_calls or [])
        ]
        text = " ".join(p.text for p in (content.parts or []) if getattr(p, "text", None))
        meta = getattr(resp, "usage_metadata", None)
        usage = {
            "input_tokens": getattr(meta, "prompt_token_count", None) or 0,
            "output_tokens": getattr(meta, "candidates_token_count", None) or 0,
        }
        return Turn(text, calls, usage)

    def add_results(
        self, results: list[tuple[ToolCall, str, bool]], note: str | None = None
    ) -> None:
        from google.genai import types

        parts = [
            types.Part.from_function_response(
                name=c.name,
                response={"error": out} if err else {"output": out},
                id=None if c.id.startswith(f"{c.name}-") else c.id,
            )
            for c, out, err in results
        ]
        if note:
            parts.append(types.Part(text=note))
        self._contents.append(types.Content(role="user", parts=parts))

    def add_user(self, text: str) -> None:
        from google.genai import types

        self._contents.append(types.Content(role="user", parts=[types.Part(text=text)]))


# --------------------------------------------------------------------- tests


class ScriptedAgent:
    """Replays prepared turns; records what the loop sent back."""

    name = "scripted"
    model = "script"

    def __init__(self, turns: list[Turn]):
        self._turns = list(turns)
        self.results_seen: list[tuple[ToolCall, str, bool]] = []
        self.user_messages: list[str] = []

    def start(self, system: str, user: str, tools: list[Tool]) -> None:
        self.system, self.user, self.tools = system, user, tools

    def next_turn(self) -> Turn:
        if not self._turns:
            return Turn("", [])
        return self._turns.pop(0)

    def add_results(
        self, results: list[tuple[ToolCall, str, bool]], note: str | None = None
    ) -> None:
        self.results_seen.extend(results)
        if note:
            self.user_messages.append(note)

    def add_user(self, text: str) -> None:
        self.user_messages.append(text)
