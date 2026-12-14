from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import RetrievalLog


class RetrievalLogRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, log: RetrievalLog) -> RetrievalLog:
        self.db.add(log)
        self.db.flush()
        return log

    def list_for_user(
        self,
        user_id: str,
        conversation_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[RetrievalLog]:
        stmt = select(RetrievalLog).where(RetrievalLog.user_id == user_id)
        if conversation_id:
            stmt = stmt.where(RetrievalLog.conversation_id == conversation_id)
        stmt = stmt.order_by(RetrievalLog.created_at.desc()).offset(offset).limit(limit)
        return list(self.db.scalars(stmt).all())

    def get_by_id_for_user(self, log_id: str, user_id: str) -> RetrievalLog | None:
        return self.db.scalar(
            select(RetrievalLog).where(
                RetrievalLog.id == log_id,
                RetrievalLog.user_id == user_id,
            )
        )

    def aggregate_for_user(self, user_id: str) -> dict[str, float | int]:
        row = self.db.execute(
            select(
                func.count(RetrievalLog.id),
                func.coalesce(func.avg(RetrievalLog.token_reduction_pct), 0.0),
                func.coalesce(func.avg(RetrievalLog.retrieval_latency_ms), 0.0),
                func.coalesce(func.sum(RetrievalLog.baseline_input_tokens), 0),
                func.coalesce(func.sum(RetrievalLog.everrecall_input_tokens), 0),
            ).where(RetrievalLog.user_id == user_id)
        ).one()
        return {
            "total_retrievals": int(row[0] or 0),
            "avg_token_reduction_pct": round(float(row[1] or 0.0), 2),
            "avg_retrieval_latency_ms": round(float(row[2] or 0.0), 2),
            "total_baseline_tokens": int(row[3] or 0),
            "total_everrecall_tokens": int(row[4] or 0),
        }
