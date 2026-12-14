from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ProviderInfoResponse(BaseModel):
    id: str
    display_name: str
    configured: bool
    default_model: str
    models: list[str]
    unavailable_reason: str | None = None


class ProvidersListResponse(BaseModel):
    default_provider: str
    providers: list[ProviderInfoResponse]


class HistoricalMessageInput(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=10000)


class ComparisonRunRequest(BaseModel):
    scenario_name: str = Field(default="Custom Comparison", min_length=1, max_length=200)
    scenario_type: Literal["same_conversation", "cross_conversation"] = "same_conversation"
    preset_id: str | None = None
    question: str = Field(min_length=1, max_length=4000)
    provider: str | None = None
    model: str | None = None
    conversation_id: str | None = None
    context_messages: list[HistoricalMessageInput] | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    similarity_threshold: float | None = Field(default=None, ge=0.0, le=1.0)


class ComparisonRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    scenario_name: str
    scenario_type: str
    question: str
    provider: str
    model: str
    conversation_id: str | None = None
    baseline_input_tokens: int
    baseline_output_tokens: int
    baseline_total_tokens: int
    baseline_usage_source: str
    baseline_latency_ms: float
    baseline_cost_usd: float | None = None
    baseline_message_count: int
    baseline_response: str
    everrecall_input_tokens: int
    everrecall_output_tokens: int
    everrecall_total_tokens: int
    everrecall_usage_source: str
    everrecall_retrieval_latency_ms: float
    everrecall_latency_ms: float
    everrecall_cost_usd: float | None = None
    retrieved_memory_count: int
    retrieval_success: bool
    reconstructed_context: str | None = None
    everrecall_response: str
    input_token_reduction_pct: float
    total_token_reduction_pct: float
    created_at: datetime


class ReproduciblePresetResponse(BaseModel):
    id: str
    name: str
    scenario_type: Literal["same_conversation", "cross_conversation"]
    description: str
    question: str
    seed_memories: list[dict]
    context_messages: list[HistoricalMessageInput]
