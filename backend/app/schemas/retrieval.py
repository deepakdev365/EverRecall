from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.memory import MemoryResponse


class MemorySearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    top_k: int | None = Field(default=None, ge=1, le=20)
    similarity_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    category: str | None = None
    keyword_filter: str | None = Field(default=None, max_length=200)
    include_superseded: bool = False


class RetrievedMemoryEvidence(BaseModel):
    memory_id: str
    version_number: int
    category: str
    content: str
    status: str
    importance: float
    confidence: float
    vector_similarity: float
    keyword_overlap: float
    composite_score: float
    accepted: bool
    filter_reason: str
    memory_origin: Literal["active_memory", "historical_version", "superseded_memory"] = "active_memory"
    is_historical: bool = False
    recorded_at: datetime | None = None
    included_in_prompt: bool = False
    source_conversation_id: str | None = None
    source_conversation_title: str | None = None
    source_message_id: str | None = None
    source_excerpt: str | None = None


class MemorySearchResponse(BaseModel):
    query: str
    top_k: int
    similarity_threshold: float
    retrieval_latency_ms: float
    historical_query_detected: bool = False
    results: list[RetrievedMemoryEvidence]
    rejected_candidates: list[RetrievedMemoryEvidence] = []
    reconstructed_context: str


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=10000)
    provider: str | None = None
    model: str | None = None
    mode: Literal["with_everrecall", "baseline"] = "with_everrecall"
    top_k: int | None = Field(default=None, ge=1, le=20)
    similarity_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    extract_memories: bool | None = None
    compare_baseline: bool = True


class TokenComparisonMetrics(BaseModel):
    baseline_input_tokens: int
    everrecall_input_tokens: int
    context_tokens: int
    response_tokens: int
    total_tokens: int
    usage_source: str
    estimated_cost_usd: float | None = None
    token_reduction_pct: float
    retrieval_latency_ms: float
    total_latency_ms: float
    baseline_message_count: int
    retrieved_memory_count: int
    methodology_note: str


class ChatResponse(BaseModel):
    conversation_id: str
    user_message_id: str
    assistant_message_id: str
    assistant_response: str
    mode: Literal["with_everrecall", "baseline"] = "with_everrecall"
    llm_provider: str
    llm_model: str
    retrieval_log_id: str | None = None
    retrieved_memory_count: int = 0
    memories_included_count: int = 0
    sent_memory_ids: list[str] = []
    memories_sent_to_llm: bool = False
    answer_source: Literal["persistent_memories", "conversation_history", "no_memory_context"] = (
        "no_memory_context"
    )
    current_conversation_history_included: bool = False
    retrieved_memories: list[RetrievedMemoryEvidence] = []
    reconstructed_context: str = ""
    extracted_memories: list[MemoryResponse] = []
    extraction_error: str | None = None
    pending_conflicts: list[MemoryResponse] = []
    token_comparison: TokenComparisonMetrics | None = None


class RetrievalLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    conversation_id: str | None = None
    query: str
    top_k: int
    similarity_threshold: float
    retrieved_count: int
    retrieved_memories_json: list[dict]
    reconstructed_context: str | None = None
    baseline_input_tokens: int
    everrecall_input_tokens: int
    context_tokens: int
    response_tokens: int
    token_reduction_pct: float
    retrieval_latency_ms: float
    total_latency_ms: float
    llm_model: str | None = None
    created_at: datetime


class SyncReconcileResponse(BaseModel):
    checked_count: int
    reindexed_count: int
    deleted_vectors_cleaned: int
    failed_count: int
    details: list[str]
