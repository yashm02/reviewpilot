"""Settings from environment variables or a local `.env` file."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REVIEWPILOT_", env_file=".env", extra="ignore")

    # auto | anthropic | gemini | static (no LLM: linter + tests only)
    provider: str = "auto"
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: str = "medium"
    gemini_models: str = (
        "gemini-3.8-flash,gemini-3.7-flash,gemini-3.6-flash,gemini-3.5-flash,gemini-3.1-flash-lite"
    )

    # docker: isolated container (default, safe for untrusted PRs) | local: plain subprocess
    sandbox: str = "docker"
    sandbox_image: str = "reviewpilot-sandbox:2"

    max_turns: int = 14
    max_tool_calls: int = 30
    max_seconds: float = 600.0
    min_confidence: float = 0.5

    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    gemini_api_key: SecretStr | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    github_token: SecretStr | None = Field(default=None, validation_alias="GITHUB_TOKEN")


@lru_cache
def get_settings() -> Settings:
    return Settings()


def make_provider(settings: Settings, choice: str | None = None):
    """Build the LLM provider; returns None for the static (no-LLM) reviewer."""
    from reviewpilot.providers import AnthropicAgent, GeminiAgent

    choice = choice or settings.provider
    if choice == "auto":
        choice = (
            "anthropic"
            if settings.anthropic_api_key
            else "gemini"
            if settings.gemini_api_key
            else "static"
        )
    if choice == "static":
        return None
    if choice == "anthropic":
        import anthropic

        key = settings.anthropic_api_key
        client = (
            anthropic.Anthropic(api_key=key.get_secret_value()) if key else anthropic.Anthropic()
        )
        return AnthropicAgent(settings.anthropic_model, settings.anthropic_effort, client=client)
    if choice == "gemini":
        if not settings.gemini_api_key:
            raise SystemExit("provider gemini needs GEMINI_API_KEY")
        models = [m.strip() for m in settings.gemini_models.split(",") if m.strip()]
        return GeminiAgent(models, settings.gemini_api_key.get_secret_value())
    raise SystemExit(f"unknown provider: {choice}")


def provider_factory(settings: Settings, choice: str | None = None):
    """For audits, which hold one conversation per step: None for the static
    reviewer, else a function returning a fresh provider each call. The first
    provider is built now, so a missing API key fails immediately."""
    first = make_provider(settings, choice)
    if first is None:
        return None
    pending = [first]

    def new_provider():
        return pending.pop() if pending else make_provider(settings, choice)

    return new_provider


def make_sandbox(settings: Settings, choice: str | None = None):
    from reviewpilot.sandbox import DockerSandbox, LocalSandbox, image_exists

    choice = choice or settings.sandbox
    if choice == "local":
        return LocalSandbox()
    if choice == "docker":
        if not image_exists(settings.sandbox_image):
            raise SystemExit(
                f"sandbox image {settings.sandbox_image} not found: run `reviewpilot sandbox-build`"
            )
        return DockerSandbox(settings.sandbox_image)
    raise SystemExit(f"unknown sandbox: {choice}")
