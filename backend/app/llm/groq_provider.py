import time

from groq import APIConnectionError, APIError, APITimeoutError, AuthenticationError, Groq, RateLimitError

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.core.logging import get_logger
from app.llm.base import BaseLLMProvider, LLMCompletionResult, LLMMessage
from app.llm.pricing import estimate_cost_usd
from app.llm.token_counter import count_messages_tokens, count_tokens

logger = get_logger(__name__)


class GroqLLMProvider(BaseLLMProvider):
    """Official Groq SDK provider implementation."""

    def __init__(self, api_key: str | None = None, default_model: str | None = None) -> None:
        settings = get_settings()
        self._api_key = (api_key if api_key is not None else settings.groq_api_key).strip()
        self._default_model = default_model or settings.groq_model
        self._timeout = settings.llm_timeout_seconds
        self._client: Groq | None = None

    @property
    def provider_name(self) -> str:
        return "groq"

    @property
    def default_model(self) -> str:
        return self._default_model

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    def _get_client(self) -> Groq:
        if not self._api_key:
            raise ExternalServiceError(
                "Groq is not configured. Set GROQ_API_KEY in your .env file."
            )
        if self._client is None:
            self._client = Groq(api_key=self._api_key, timeout=self._timeout)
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
        payload = [{"role": m.role, "content": m.content} for m in messages]

        kwargs: dict = {
            "model": target_model,
            "messages": payload,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        started = time.perf_counter()
        try:
            response = client.chat.completions.create(**kwargs)
        except AuthenticationError as exc:
            logger.warning("Groq authentication failed: %s", exc)
            raise ExternalServiceError("Groq API key is invalid or unauthorized.") from exc
        except RateLimitError as exc:
            logger.warning("Groq rate limit encountered: %s", exc)
            raise ExternalServiceError("Groq API rate limit exceeded. Please retry shortly.") from exc
        except APITimeoutError as exc:
            logger.warning("Groq timeout encountered: %s", exc)
            raise ExternalServiceError("Groq API request timed out.") from exc
        except (APIConnectionError, APIError) as exc:
            logger.error("Groq API failure: %s", exc)
            raise ExternalServiceError("Groq API request failed. Check service status and model access.") from exc
        except Exception as exc:
            logger.exception("Unexpected Groq integration error")
            raise ExternalServiceError("Unexpected error communicating with Groq API.") from exc

        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        choice = response.choices[0]
        content = (choice.message.content or "").strip()
        usage = getattr(response, "usage", None)
        api_prompt = getattr(usage, "prompt_tokens", None) if usage else None
        api_completion = getattr(usage, "completion_tokens", None) if usage else None
        api_total = getattr(usage, "total_tokens", None) if usage else None

        if api_prompt is not None and api_completion is not None:
            prompt_tokens = int(api_prompt)
            completion_tokens = int(api_completion)
            total_tokens = int(api_total or (prompt_tokens + completion_tokens))
            usage_source = "provider_api"
        else:
            prompt_tokens = count_messages_tokens(payload)
            completion_tokens = count_tokens(content)
            total_tokens = prompt_tokens + completion_tokens
            usage_source = "estimated_tokenizer"

        resolved_model = getattr(response, "model", target_model) or target_model
        return LLMCompletionResult(
            content=content,
            model=resolved_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            provider=self.provider_name,
            usage_source=usage_source,
            estimated_cost_usd=estimate_cost_usd(resolved_model, prompt_tokens, completion_tokens),
            latency_ms=latency_ms,
        )


def get_llm_provider() -> BaseLLMProvider:
    return GroqLLMProvider()
