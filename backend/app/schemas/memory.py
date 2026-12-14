from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_MEMORY_CATEGORIES = (
    "preference",
    "education",
    "skill",
    "project",
    "goal",
    "decision",
    "fact",
    "learning",
    "temporary",
    "other",
)

MemoryCategory = Literal[
    "preference",
    "education",
    "skill",
    "project",
    "goal",
    "decision",
    "fact",
    "learning",
    "temporary",
    "other",
]


def normalize_category(value: str) -> str:
    cleaned = value.strip().lower()
    aliases = {
        "preferences": "preference",
        "personal_preference": "preference",
        "personal preference": "preference",
        "skills": "skill",
        "projects": "project",
        "goals": "goal",
        "decisions": "decision",
        "facts": "fact",
        "important_fact": "fact",
        "learning_interest": "learning",
        "temp": "temporary",
    }
    mapped = aliases.get(cleaned, cleaned)
    return mapped if mapped in ALLOWED_MEMORY_CATEGORIES else "other"


class MemoryCreateRequest(BaseModel):
    category: str = Field(default="fact", min_length=2, max_length=64)
    content: str = Field(min_length=3, max_length=4000)
    importance: float = Field(default=0.7, ge=0.0, le=1.0)
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    change_reason: str = Field(default="Manually created by user", max_length=500)

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        return normalize_category(v)


class MemoryUpdateRequest(BaseModel):
    category: str | None = Field(default=None, min_length=2, max_length=64)
    content: str | None = Field(default=None, min_length=3, max_length=4000)
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    change_reason: str = Field(default="Updated by user", min_length=2, max_length=500)

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str | None) -> str | None:
        return normalize_category(v) if v is not None else None


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    category: str
    content: str
    importance: float
    confidence: float
    status: str
    current_version: int
    supersedes_memory_id: str | None = None
    conflict_reason: str | None = None
    vector_id: str | None = None
    embedding_model: str | None = None
    embedding_status: str
    sync_error: str | None = None
    last_synced_at: datetime | None = None
    source_conversation_id: str | None = None
    source_conversation_title: str | None = None
    source_message_id: str | None = None
    source_excerpt: str | None = None
    created_at: datetime
    updated_at: datetime


class BackfillResponse(BaseModel):
    conversations_scanned: int
    messages_scanned: int
    memories_created: int
    memories_updated: int
    pending_conflicts: int
    errors: list[str] = []


class MemoryVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    memory_id: str
    branch_id: str | None = None
    version_number: int
    category: str
    content: str
    importance: float
    confidence: float
    change_reason: str
    change_type: str
    created_by_user_id: str
    created_at: datetime


class MemoryVersionDiffResponse(BaseModel):
    memory_id: str
    from_version: MemoryVersionResponse
    to_version: MemoryVersionResponse
    content_changed: bool
    category_changed: bool
    importance_delta: float
    unified_diff: list[str]


class MemoryRestoreRequest(BaseModel):
    target_version_number: int = Field(ge=1)
    reason: str = Field(default="Restored previous memory version", min_length=2, max_length=500)


class MemorySourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    memory_id: str
    version_id: str | None = None
    conversation_id: str | None = None
    conversation_title: str | None = None
    message_id: str | None = None
    source_excerpt: str | None = None
    source_timestamp: datetime | None = None
    extraction_timestamp: datetime


class ConflictResolveRequest(BaseModel):
    action: Literal["confirm_update", "keep_both", "reject_new"]
    reason: str | None = Field(default=None, max_length=500)


class ExtractedMemoryItem(BaseModel):
    category: str
    content: str = Field(min_length=3, max_length=2000)
    importance: float = Field(default=0.7, ge=0.0, le=1.0)
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        return normalize_category(v)


class MemoryExtractionOutput(BaseModel):
    memories: list[ExtractedMemoryItem] = Field(default_factory=list)


class ConflictAnalysisOutput(BaseModel):
    relationship: Literal["new", "duplicate", "update", "contradiction", "uncertain"]
    reason: str = Field(min_length=2, max_length=500)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    merged_content: str | None = Field(default=None, max_length=2000)
