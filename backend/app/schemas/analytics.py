from pydantic import BaseModel


class CategoryCount(BaseModel):
    category: str
    count: int


class DailyTrendPoint(BaseModel):
    date: str
    memories_created: int
    memory_updates: int
    retrievals: int


class RecentActivityItem(BaseModel):
    id: str
    activity_type: str
    summary: str
    timestamp: str


class DashboardAnalyticsResponse(BaseModel):
    total_conversations: int
    total_memories: int
    active_memories: int
    superseded_memories: int
    pending_conflicts: int
    total_memory_updates: int
    total_retrievals: int
    avg_token_reduction_pct: float
    avg_retrieval_latency_ms: float
    total_baseline_tokens: int
    total_everrecall_tokens: int
    category_distribution: list[CategoryCount]
    recent_activity: list[RecentActivityItem]


class TokenUsageAnalyticsResponse(BaseModel):
    sample_count: int
    avg_baseline_input_tokens: float
    avg_everrecall_input_tokens: float
    avg_context_tokens: float
    avg_response_tokens: float
    avg_token_reduction_pct: float
    avg_retrieval_latency_ms: float
    avg_total_latency_ms: float
    daily_trends: list[DailyTrendPoint]
    recent_comparisons: list[dict]
    disclosure_note: str
