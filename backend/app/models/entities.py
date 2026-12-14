import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # User retrieval & memory preferences
    retrieval_top_k: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    similarity_threshold: Mapped[float] = mapped_column(Float, default=0.24, nullable=False)
    max_context_tokens: Mapped[int] = mapped_column(Integer, default=1500, nullable=False)
    auto_extract_memories: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    memories: Mapped[list["Memory"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="conversations")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="Message.created_at"
    )

    __table_args__ = (Index("ix_conversations_user_updated", "user_id", "updated_at"),)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)  # user | assistant | system
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")

    __table_args__ = (Index("ix_messages_conv_created", "conversation_id", "created_at"),)


class Memory(Base):
    __tablename__ = "memories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    importance: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.85, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="active", nullable=False, index=True
    )  # active | superseded | pending_confirmation | deleted
    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    active_branch_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    supersedes_memory_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("memories.id", ondelete="SET NULL"), nullable=True
    )
    conflict_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Vector index synchronization fields (MySQL = primary truth, ChromaDB = search index)
    vector_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    embedding_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    embedding_status: Mapped[str] = mapped_column(
        String(32), default="pending", nullable=False, index=True
    )  # pending | synced | failed | deleted
    sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="memories")
    versions: Mapped[list["MemoryVersion"]] = relationship(
        back_populates="memory",
        cascade="all, delete-orphan",
        order_by="MemoryVersion.version_number.desc()",
    )
    sources: Mapped[list["MemorySource"]] = relationship(
        back_populates="memory", cascade="all, delete-orphan"
    )
    branches: Mapped[list["MemoryBranch"]] = relationship(
        back_populates="memory", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_memories_user_status", "user_id", "status"),
        Index("ix_memories_user_category", "user_id", "category"),
    )


class MemoryBranch(Base):
    __tablename__ = "memory_branches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    memory_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("memories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_name: Mapped[str] = mapped_column(String(100), default="main", nullable=False)
    parent_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    memory: Mapped["Memory"] = relationship(back_populates="branches")

    __table_args__ = (UniqueConstraint("memory_id", "branch_name", name="uq_memory_branch_name"),)


class MemoryVersion(Base):
    __tablename__ = "memory_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    memory_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("memories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    branch_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("memory_branches.id", ondelete="SET NULL"), nullable=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    importance: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    change_reason: Mapped[str] = mapped_column(String(500), nullable=False)
    change_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # created | updated | conflict_resolved | restored | user_edited
    created_by_user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    memory: Mapped["Memory"] = relationship(back_populates="versions")

    __table_args__ = (
        UniqueConstraint("memory_id", "version_number", name="uq_memory_version_num"),
        Index("ix_memory_versions_mem_ver", "memory_id", "version_number"),
    )


class MemorySource(Base):
    __tablename__ = "memory_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    memory_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("memories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("memory_versions.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    message_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("messages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    extraction_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    memory: Mapped["Memory"] = relationship(back_populates="sources")


class RetrievalLog(Base):
    __tablename__ = "retrieval_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    query: Mapped[str] = mapped_column(Text, nullable=False)
    top_k: Mapped[int] = mapped_column(Integer, nullable=False)
    similarity_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    retrieved_count: Mapped[int] = mapped_column(Integer, nullable=False)
    retrieved_memories_json: Mapped[list] = mapped_column(JSON, nullable=False)
    reconstructed_context: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Token efficiency & latency telemetry
    baseline_input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    everrecall_input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    context_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    response_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    token_reduction_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    retrieval_latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    llm_model: Mapped[str | None] = mapped_column(String(128), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (Index("ix_retrieval_logs_user_created", "user_id", "created_at"),)


class ComparisonRun(Base):
    __tablename__ = "comparison_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    scenario_name: Mapped[str] = mapped_column(String(200), nullable=False)
    scenario_type: Mapped[str] = mapped_column(
        String(32), default="same_conversation", nullable=False
    )  # same_conversation | cross_conversation
    question: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)

    # Mode A: Without EverRecall (baseline full context or zero-history baseline)
    baseline_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline_total_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline_usage_source: Mapped[str] = mapped_column(String(32), nullable=False)
    baseline_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    baseline_response: Mapped[str] = mapped_column(Text, nullable=False)

    # Mode B: With EverRecall (selective memory retrieval)
    everrecall_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    everrecall_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    everrecall_total_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    everrecall_usage_source: Mapped[str] = mapped_column(String(32), nullable=False)
    everrecall_retrieval_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    everrecall_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    everrecall_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    retrieved_memory_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    retrieval_success: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reconstructed_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    everrecall_response: Mapped[str] = mapped_column(Text, nullable=False)

    # Computed savings
    input_token_reduction_pct: Mapped[float] = mapped_column(Float, nullable=False)
    total_token_reduction_pct: Mapped[float] = mapped_column(Float, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (Index("ix_comparison_runs_user_created", "user_id", "created_at"),)

