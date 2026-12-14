from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.entities import Memory, MemoryBranch, MemorySource, MemoryVersion


class MemoryRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_memory(
        self,
        user_id: str,
        category: str,
        content: str,
        importance: float,
        confidence: float,
        status: str = "active",
        supersedes_memory_id: str | None = None,
        conflict_reason: str | None = None,
    ) -> Memory:
        memory = Memory(
            user_id=user_id,
            category=category,
            content=content,
            importance=importance,
            confidence=confidence,
            status=status,
            current_version=1,
            supersedes_memory_id=supersedes_memory_id,
            conflict_reason=conflict_reason,
            embedding_status="pending",
        )
        self.db.add(memory)
        self.db.flush()

        # Default linear branch
        branch = MemoryBranch(memory_id=memory.id, branch_name="main", is_default=True, status="active")
        self.db.add(branch)
        self.db.flush()

        memory.active_branch_id = branch.id
        self.db.flush()
        return memory

    def get_by_id_for_user(
        self, memory_id: str, user_id: str, include_deleted: bool = False
    ) -> Memory | None:
        stmt = select(Memory).where(Memory.id == memory_id, Memory.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(Memory.status != "deleted")
        return self.db.scalar(stmt)

    def get_many_by_ids_for_user(
        self, memory_ids: list[str], user_id: str, include_superseded: bool = False
    ) -> list[Memory]:
        if not memory_ids:
            return []
        allowed_statuses = ["active"]
        if include_superseded:
            allowed_statuses.extend(["superseded", "pending_confirmation"])
        stmt = select(Memory).where(
            Memory.id.in_(memory_ids),
            Memory.user_id == user_id,
            Memory.status.in_(allowed_statuses),
        )
        return list(self.db.scalars(stmt).all())

    def list_for_user(
        self,
        user_id: str,
        category: str | None = None,
        status: str | None = None,
        search_text: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Memory]:
        stmt = select(Memory).where(Memory.user_id == user_id)
        if status:
            stmt = stmt.where(Memory.status == status)
        else:
            stmt = stmt.where(Memory.status != "deleted")
        if category:
            stmt = stmt.where(Memory.category == category)
        if search_text:
            like = f"%{search_text.strip()}%"
            stmt = stmt.where(or_(Memory.content.ilike(like), Memory.category.ilike(like)))
        stmt = stmt.order_by(Memory.updated_at.desc()).offset(offset).limit(limit)
        return list(self.db.scalars(stmt).all())

    def list_needing_sync(self, user_id: str | None = None) -> list[Memory]:
        stmt = select(Memory).where(
            Memory.embedding_status.in_(["pending", "failed", "deleted"]),
        )
        if user_id:
            stmt = stmt.where(Memory.user_id == user_id)
        return list(self.db.scalars(stmt).all())

    def list_all_active_for_user(self, user_id: str) -> list[Memory]:
        stmt = select(Memory).where(Memory.user_id == user_id, Memory.status == "active")
        return list(self.db.scalars(stmt).all())

    def list_superseded_for_user(self, user_id: str, limit: int = 100) -> list[Memory]:
        stmt = (
            select(Memory)
            .where(Memory.user_id == user_id, Memory.status == "superseded")
            .order_by(Memory.updated_at.desc())
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())

    def add_version(
        self,
        memory_id: str,
        branch_id: str | None,
        version_number: int,
        category: str,
        content: str,
        importance: float,
        confidence: float,
        change_reason: str,
        change_type: str,
        created_by_user_id: str,
    ) -> MemoryVersion:
        version = MemoryVersion(
            memory_id=memory_id,
            branch_id=branch_id,
            version_number=version_number,
            category=category,
            content=content,
            importance=importance,
            confidence=confidence,
            change_reason=change_reason[:500],
            change_type=change_type,
            created_by_user_id=created_by_user_id,
        )
        self.db.add(version)
        self.db.flush()
        return version

    def list_versions(self, memory_id: str) -> list[MemoryVersion]:
        stmt = (
            select(MemoryVersion)
            .where(MemoryVersion.memory_id == memory_id)
            .order_by(MemoryVersion.version_number.desc())
        )
        return list(self.db.scalars(stmt).all())

    def get_version_by_id(self, memory_id: str, version_id: str) -> MemoryVersion | None:
        return self.db.scalar(
            select(MemoryVersion).where(
                MemoryVersion.memory_id == memory_id,
                MemoryVersion.id == version_id,
            )
        )

    def get_version_by_number(self, memory_id: str, version_number: int) -> MemoryVersion | None:
        return self.db.scalar(
            select(MemoryVersion).where(
                MemoryVersion.memory_id == memory_id,
                MemoryVersion.version_number == version_number,
            )
        )

    def add_source(
        self,
        memory_id: str,
        version_id: str | None,
        user_id: str,
        conversation_id: str | None,
        message_id: str | None,
        source_excerpt: str | None,
        source_timestamp=None,
    ) -> MemorySource:
        source = MemorySource(
            memory_id=memory_id,
            version_id=version_id,
            user_id=user_id,
            conversation_id=conversation_id,
            message_id=message_id,
            source_excerpt=source_excerpt,
            source_timestamp=source_timestamp,
        )
        self.db.add(source)
        self.db.flush()
        return source

    def list_sources(self, memory_id: str) -> list[MemorySource]:
        stmt = (
            select(MemorySource)
            .where(MemorySource.memory_id == memory_id)
            .order_by(MemorySource.extraction_timestamp.desc())
        )
        return list(self.db.scalars(stmt).all())

    def count_stats_for_user(self, user_id: str) -> dict[str, int]:
        rows = self.db.execute(
            select(Memory.status, func.count(Memory.id))
            .where(Memory.user_id == user_id, Memory.status != "deleted")
            .group_by(Memory.status)
        ).all()
        counts = {status: int(cnt) for status, cnt in rows}
        version_count = self.db.scalar(
            select(func.count(MemoryVersion.id))
            .join(Memory, MemoryVersion.memory_id == Memory.id)
            .where(Memory.user_id == user_id, Memory.status != "deleted")
        )
        total = sum(counts.values())
        updates = max(0, int(version_count or 0) - total)
        return {
            "total": total,
            "active": counts.get("active", 0),
            "superseded": counts.get("superseded", 0),
            "pending_confirmation": counts.get("pending_confirmation", 0),
            "updates": updates,
        }

    def category_distribution_for_user(self, user_id: str) -> list[tuple[str, int]]:
        rows = self.db.execute(
            select(Memory.category, func.count(Memory.id))
            .where(Memory.user_id == user_id, Memory.status == "active")
            .group_by(Memory.category)
            .order_by(func.count(Memory.id).desc())
        ).all()
        return [(cat, int(cnt)) for cat, cnt in rows]

    def sync_status_counts(self, user_id: str) -> dict[str, int]:
        rows = self.db.execute(
            select(Memory.embedding_status, func.count(Memory.id))
            .where(Memory.user_id == user_id)
            .group_by(Memory.embedding_status)
        ).all()
        return {status: int(cnt) for status, cnt in rows}
