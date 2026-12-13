from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Memory, MemoryVersion, RetrievalLog
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.memory_repo import MemoryRepository
from app.repositories.retrieval_log_repo import RetrievalLogRepository
from app.schemas.analytics import (
    CategoryCount,
    DailyTrendPoint,
    DashboardAnalyticsResponse,
    RecentActivityItem,
    TokenUsageAnalyticsResponse,
)


class AnalyticsService:
    """Aggregates real telemetry from MySQL conversations, memories, versions, and retrieval logs."""

    def get_dashboard(self, db: Session, user_id: str) -> DashboardAnalyticsResponse:
        conv_repo = ConversationRepository(db)
        mem_repo = MemoryRepository(db)
        log_repo = RetrievalLogRepository(db)

        total_convs = conv_repo.count_for_user(user_id)
        mem_stats = mem_repo.count_stats_for_user(user_id)
        ret_stats = log_repo.aggregate_for_user(user_id)
        cat_dist = [
            CategoryCount(category=cat, count=cnt)
            for cat, cnt in mem_repo.category_distribution_for_user(user_id)
        ]

        # Recent activity from latest memories and retrieval logs
        recent_items: list[RecentActivityItem] = []
        latest_mems = mem_repo.list_for_user(user_id, limit=5)
        for m in latest_mems:
            recent_items.append(
                RecentActivityItem(
                    id=m.id,
                    activity_type=f"memory_{m.status}",
                    summary=f"[{m.category} v{m.current_version}] {m.content[:90]}",
                    timestamp=m.updated_at.isoformat(),
                )
            )
        latest_logs = log_repo.list_for_user(user_id, limit=5)
        for log in latest_logs:
            recent_items.append(
                RecentActivityItem(
                    id=log.id,
                    activity_type="retrieval",
                    summary=f"Retrieved {log.retrieved_count} memories for '{log.query[:70]}'",
                    timestamp=log.created_at.isoformat(),
                )
            )
        recent_items.sort(key=lambda x: x.timestamp, reverse=True)

        return DashboardAnalyticsResponse(
            total_conversations=total_convs,
            total_memories=mem_stats["total"],
            active_memories=mem_stats["active"],
            superseded_memories=mem_stats["superseded"],
            pending_conflicts=mem_stats["pending_confirmation"],
            total_memory_updates=mem_stats["updates"],
            total_retrievals=int(ret_stats["total_retrievals"]),
            avg_token_reduction_pct=float(ret_stats["avg_token_reduction_pct"]),
            avg_retrieval_latency_ms=float(ret_stats["avg_retrieval_latency_ms"]),
            total_baseline_tokens=int(ret_stats["total_baseline_tokens"]),
            total_everrecall_tokens=int(ret_stats["total_everrecall_tokens"]),
            category_distribution=cat_dist,
            recent_activity=recent_items[:10],
        )

    def get_token_usage(self, db: Session, user_id: str) -> TokenUsageAnalyticsResponse:
        logs = list(
            db.scalars(
                select(RetrievalLog)
                .where(RetrievalLog.user_id == user_id)
                .order_by(RetrievalLog.created_at.desc())
                .limit(100)
            ).all()
        )
        sample_count = len(logs)

        if sample_count == 0:
            avg_base = avg_ever = avg_ctx = avg_resp = avg_red = avg_ret_ms = avg_tot_ms = 0.0
        else:
            avg_base = round(sum(log.baseline_input_tokens for log in logs) / sample_count, 2)
            avg_ever = round(sum(log.everrecall_input_tokens for log in logs) / sample_count, 2)
            avg_ctx = round(sum(log.context_tokens for log in logs) / sample_count, 2)
            avg_resp = round(sum(log.response_tokens for log in logs) / sample_count, 2)
            avg_red = round(sum(log.token_reduction_pct for log in logs) / sample_count, 2)
            avg_ret_ms = round(sum(log.retrieval_latency_ms for log in logs) / sample_count, 2)
            avg_tot_ms = round(sum(log.total_latency_ms for log in logs) / sample_count, 2)

        # Daily trends across memories, versions, and retrieval logs
        daily: dict[str, dict[str, int]] = defaultdict(
            lambda: {"memories_created": 0, "memory_updates": 0, "retrievals": 0}
        )
        mems = list(
            db.scalars(
                select(Memory).where(Memory.user_id == user_id, Memory.status != "deleted")
            ).all()
        )
        for m in mems:
            day = m.created_at.date().isoformat()
            daily[day]["memories_created"] += 1

        versions = list(
            db.scalars(
                select(MemoryVersion)
                .join(Memory, MemoryVersion.memory_id == Memory.id)
                .where(Memory.user_id == user_id, MemoryVersion.version_number > 1)
            ).all()
        )
        for v in versions:
            day = v.created_at.date().isoformat()
            daily[day]["memory_updates"] += 1

        for log in logs:
            day = log.created_at.date().isoformat()
            daily[day]["retrievals"] += 1

        trends = [
            DailyTrendPoint(
                date=day,
                memories_created=vals["memories_created"],
                memory_updates=vals["memory_updates"],
                retrievals=vals["retrievals"],
            )
            for day, vals in sorted(daily.items())
        ]

        recent_comparisons = [
            {
                "id": log.id,
                "query": log.query[:80],
                "retrieved_count": log.retrieved_count,
                "baseline_input_tokens": log.baseline_input_tokens,
                "everrecall_input_tokens": log.everrecall_input_tokens,
                "token_reduction_pct": log.token_reduction_pct,
                "retrieval_latency_ms": log.retrieval_latency_ms,
                "total_latency_ms": log.total_latency_ms,
                "created_at": log.created_at.isoformat(),
            }
            for log in logs[:20]
        ]

        return TokenUsageAnalyticsResponse(
            sample_count=sample_count,
            avg_baseline_input_tokens=avg_base,
            avg_everrecall_input_tokens=avg_ever,
            avg_context_tokens=avg_ctx,
            avg_response_tokens=avg_resp,
            avg_token_reduction_pct=avg_red,
            avg_retrieval_latency_ms=avg_ret_ms,
            avg_total_latency_ms=avg_tot_ms,
            daily_trends=trends,
            recent_comparisons=recent_comparisons,
            disclosure_note=(
                "Token Reduction (%) = ((Baseline Input Tokens - EverRecall Input Tokens) / Baseline Input Tokens) * 100. "
                "Memory extraction uses additional LLM calls, and ChromaDB retrieval adds embedding/query latency. "
                "EverRecall yields net token savings primarily on longer multi-turn or cross-session histories."
            ),
        )
