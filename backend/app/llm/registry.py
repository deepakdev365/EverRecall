from dataclasses import dataclass

from app.core.config import get_settings
from app.core.exceptions import BadRequestError
from app.llm.base import BaseLLMProvider
from app.llm.gemini_provider import GeminiLLMProvider
from app.llm.groq_provider import GroqLLMProvider
from app.llm.openai_provider import OpenAILLMProvider

SUPPORTED_PROVIDERS = ("groq", "gemini", "openai")


@dataclass(slots=True)
class ProviderDescriptor:
    id: str
    display_name: str
    configured: bool
    default_model: str
    models: list[str]
    unavailable_reason: str | None = None


class ProviderRegistry:
    """Resolves and validates provider adapters without exposing credentials."""

    def __init__(self, override_provider: BaseLLMProvider | None = None) -> None:
        self._override = override_provider

    def list_providers(self) -> list[ProviderDescriptor]:
        settings = get_settings()
        return [
            ProviderDescriptor(
                id="groq",
                display_name="Groq",
                configured=settings.groq_configured or (
                    self._override is not None and self._override.provider_name in ("groq", "mock-groq")
                ),
                default_model=settings.groq_model,
                models=settings.model_list_for("groq") or [settings.groq_model],
                unavailable_reason=None
                if settings.groq_configured
                else "GROQ_API_KEY is not configured in backend .env",
            ),
            ProviderDescriptor(
                id="gemini",
                display_name="Google Gemini",
                configured=settings.gemini_configured,
                default_model=settings.gemini_model,
                models=settings.model_list_for("gemini") or [settings.gemini_model],
                unavailable_reason=None
                if settings.gemini_configured
                else "GEMINI_API_KEY is not configured in backend .env",
            ),
            ProviderDescriptor(
                id="openai",
                display_name="OpenAI",
                configured=settings.openai_configured,
                default_model=settings.openai_model,
                models=settings.model_list_for("openai") or [settings.openai_model],
                unavailable_reason=None
                if settings.openai_configured
                else "OPENAI_API_KEY is not configured in backend .env",
            ),
        ]

    def resolve(
        self, provider_name: str | None = None, model_name: str | None = None
    ) -> tuple[BaseLLMProvider, str]:
        settings = get_settings()
        chosen = (provider_name or settings.default_llm_provider or "groq").strip().lower()

        if chosen not in SUPPORTED_PROVIDERS:
            raise BadRequestError(
                f"Unsupported LLM provider '{chosen}'. Supported providers: {', '.join(SUPPORTED_PROVIDERS)}"
            )

        if self._override is not None:
            target_model = model_name or self._override.default_model
            return self._override, target_model

        if chosen == "groq":
            adapter: BaseLLMProvider = GroqLLMProvider()
        elif chosen == "gemini":
            adapter = GeminiLLMProvider()
        else:
            adapter = OpenAILLMProvider()

        target_model = (model_name or adapter.default_model).strip()
        return adapter, target_model

    def resolve_first_available_for_extraction(
        self, preferred_provider: str | None = None, preferred_model: str | None = None
    ) -> tuple[BaseLLMProvider, str] | None:
        """Returns the preferred provider if configured, else any configured provider for extraction."""
        if self._override is not None:
            return self._override, (preferred_model or self._override.default_model)

        try:
            adapter, model = self.resolve(preferred_provider, preferred_model)
            if adapter.is_configured:
                return adapter, model
        except BadRequestError:
            pass

        for p_id in SUPPORTED_PROVIDERS:
            adapter, model = self.resolve(p_id, None)
            if adapter.is_configured:
                return adapter, model
        return None
