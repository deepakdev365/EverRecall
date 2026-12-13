from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal


@dataclass(slots=True)
class LLMMessage:
    role: str
    content: str


@dataclass(slots=True)
class LLMCompletionResult:
    content: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    provider: str
    usage_source: Literal["provider_api", "estimated_tokenizer"] = "estimated_tokenizer"
    estimated_cost_usd: float | None = None
    latency_ms: float = 0.0


class BaseLLMProvider(ABC):
    """Abstract interface for LLM providers so Groq, Gemini, and OpenAI share one contract."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        ...

    @property
    @abstractmethod
    def default_model(self) -> str:
        ...

    @property
    @abstractmethod
    def is_configured(self) -> bool:
        ...

    @abstractmethod
    def complete(
        self,
        messages: list[LLMMessage],
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
        json_mode: bool = False,
    ) -> LLMCompletionResult:
        ...
