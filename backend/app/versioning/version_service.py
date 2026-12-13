import difflib

from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, NotFoundError
from app.models.entities import Memory, MemoryVersion
from app.repositories.memory_repo import MemoryRepository
from app.retrieval.sync_reconciler import SyncReconciler
from app.schemas.memory import MemoryVersionDiffResponse, MemoryVersionResponse


class VersioningService:
    """Manages immutable memory versions, diffs, and non-destructive restores."""

    def __init__(self, sync_reconciler: SyncReconciler | None = None) -> None:
        self.sync_reconciler = sync_reconciler

    def list_versions(self, db: Session, user_id: str, memory_id: str) -> list[MemoryVersion]:
        repo = MemoryRepository(db)
        memory = repo.get_by_id_for_user(memory_id, user_id)
        if not memory:
            raise NotFoundError("Memory")
        return repo.list_versions(memory.id)

    def get_version(
        self, db: Session, user_id: str, memory_id: str, version_id: str
    ) -> MemoryVersion:
        repo = MemoryRepository(db)
        memory = repo.get_by_id_for_user(memory_id, user_id)
        if not memory:
            raise NotFoundError("Memory")
        version = repo.get_version_by_id(memory.id, version_id)
        if not version:
            raise NotFoundError("Memory version")
        return version

    def compare_versions(
        self,
        db: Session,
        user_id: str,
        memory_id: str,
        from_version_number: int,
        to_version_number: int,
    ) -> MemoryVersionDiffResponse:
        repo = MemoryRepository(db)
        memory = repo.get_by_id_for_user(memory_id, user_id)
        if not memory:
            raise NotFoundError("Memory")

        v_from = repo.get_version_by_number(memory.id, from_version_number)
        v_to = repo.get_version_by_number(memory.id, to_version_number)
        if not v_from or not v_to:
            raise NotFoundError("Requested memory version")

        diff_lines = list(
            difflib.unified_diff(
                v_from.content.splitlines(),
                v_to.content.splitlines(),
                fromfile=f"v{v_from.version_number}",
                tofile=f"v{v_to.version_number}",
                lineterm="",
            )
        )
        return MemoryVersionDiffResponse(
            memory_id=memory.id,
            from_version=MemoryVersionResponse.model_validate(v_from),
            to_version=MemoryVersionResponse.model_validate(v_to),
            content_changed=v_from.content != v_to.content,
            category_changed=v_from.category != v_to.category,
            importance_delta=round(v_to.importance - v_from.importance, 4),
            unified_diff=diff_lines,
        )

    def restore_version(
        self,
        db: Session,
        user_id: str,
        memory_id: str,
        target_version_number: int,
        reason: str,
    ) -> Memory:
        repo = MemoryRepository(db)
        memory = repo.get_by_id_for_user(memory_id, user_id)
        if not memory:
            raise NotFoundError("Memory")

        target = repo.get_version_by_number(memory.id, target_version_number)
        if not target:
            raise NotFoundError(f"Version v{target_version_number}")

        if target.version_number == memory.current_version and memory.content == target.content:
            raise BadRequestError("Target version is already the current version")

        next_version_number = memory.current_version + 1
        memory.category = target.category
        memory.content = target.content
        memory.importance = target.importance
        memory.confidence = target.confidence
        memory.status = "active"
        memory.current_version = next_version_number
        memory.embedding_status = "pending"
        db.add(memory)
        db.flush()

        repo.add_version(
            memory_id=memory.id,
            branch_id=memory.active_branch_id,
            version_number=next_version_number,
            category=target.category,
            content=target.content,
            importance=target.importance,
            confidence=target.confidence,
            change_reason=f"Restored from v{target_version_number}: {reason}",
            change_type="restored",
            created_by_user_id=user_id,
        )

        if self.sync_reconciler is not None:
            self.sync_reconciler.sync_memory_now(db, memory)

        db.commit()
        db.refresh(memory)
        return memory
