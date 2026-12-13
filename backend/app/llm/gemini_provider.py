import time

from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.core.logging import get_logger
from app.llm.base import BaseLLMProvider, LLMCompletionResult, LLMMessage
from app.llm.pricing import estimate_cost_usd
from app.llm.token_counter import count_messages_tokens, count_tokens

logger = get_logger(__name__)


class GeminiLLMProvider(BaseLLMProvider):
    """Official Google GenAI SDK provider implementation."""

    def __init__(self, api_key: str | None = None, default_model: str | None = None) -> None:
        settings = get_settings()
        self._api_key = (
            api_key if api_key is not None else settings.effective_gemini_api_key
        ).strip()
        self._default_model = default_model or settings.gemini_model
        self._timeout = settings.llm_timeout_seconds
        self._client: genai.Client | None = None

    @property
    def provider_name(self) -> str:
        return "gemini"

    @property
    def default_model(self) -> str:
        return self._default_model

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    def _get_client(self) -> genai.Client:
        if not self._api_key:
            raise ExternalServiceError(
                "Google Gemini is not configured. Set GEMINI_API_KEY in your .env file."
            )
        if self._client is None:
            self._client = genai.Client(
                api_key=self._api_key,
                http_options=genai_types.HttpOptions(timeout=self._timeout * 1000),
            )
        return self._client

    def complete(
        self,
        messages: list[LLMMessage],
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        json_mode: bool = False,
    ) -> LLMCompletionResult:
        client = self._get_client()
        target_model = model or self._default_model

        system_parts: list[str] = []
        contents: list[genai_types.Content] = []
        payload_dicts = [{"role": m.role, "content": m.content} for m in messages]

        for m in messages:
            if m.role == "system":
                system_parts.append(m.content)
            else:
                gemini_role = "model" if m.role == "assistant" else "user"
                contents.append(
                    genai_types.Content(
                        role=gemini_role,
                        parts=[genai_types.Part.from_text(text=m.content)],
                    )
                )

        if not contents:
            contents = [genai_types.Content(role="user", parts=[genai_types.Part.from_text(text="")])]

        config_kwargs: dict = {
            "temperature": temperature,
            "max_output_tokens": max_tokens,
        }
        if system_parts:
            config_kwargs["system_instruction"] = "\n\n".join(system_parts)
        if json_mode:
            config_kwargs["response_mime_type"] = "application/json"

        config = genai_types.GenerateContentConfig(**config_kwargs)

        started = time.perf_counter()
        try:
            response = client.models.generate_content(
                model=target_model,
                contents=contents,
                config=config,
            )
        except genai_errors.APIError as exc:
            logger.error("Gemini API error (%s): %s", getattr(exc, "code", "unknown"), exc)
            code = getattr(exc, "code", None)
            if code in (401, 403):
                raise ExternalServiceError("Gemini API key is invalid or unauthorized.") from exc
            if code == 429:
                raise ExternalServiceError("Gemini API rate limit exceeded. Please retry shortly.") from exc
            raise ExternalServiceError("Google Gemini API request failed. Check model availability and credentials.") from exc
        except Exception as exc:
            logger.exception("Unexpected Gemini integration error")
            raise ExternalServiceError("Unexpected error communicating with Google Gemini API.") from exc

        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        content = (getattr(response, "text", None) or "").strip()
        usage = getattr(response, "usage_metadata", None)
        api_prompt = getattr(usage, "prompt_token_count", None) if usage else None
        api_completion = getattr(usage, "candidates_token_count", None) if usage else None
        api_total = getattr(usage, "total_token_count", None) if usage else None

        if api_prompt is not None and api_completion is not None:
            prompt_tokens = int(api_prompt)
            completion_tokens = int(api_completion)
            total_tokens = int(api_total or (prompt_tokens + completion_tokens))
            usage_source = "provider_api"
        else:
            prompt_tokens = count_messages_tokens(payload_dicts)
            completion_tokens = count_tokens(content)
            total_tokens = prompt_tokens + completion_tokens
            usage_source = "estimated_tokenizer"

        return LLMCompletionResult(
            content=content,
            model=target_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            provider=self.provider_name,
            usage_source=usage_source,
            estimated_cost_usd=estimate_cost_usd(target_model, prompt_tokens, completion_tokens),
            latency_ms=latency_ms,
        )
