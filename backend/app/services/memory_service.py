from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, NotFoundError
from app.models.entities import Memory
from app.provenance.provenance_service import ProvenanceService
from app.repositories.memory_repo import MemoryRepository
from app.retrieval.sync_reconciler import SyncReconciler
from app.schemas.memory import (
    ConflictResolveRequest,
    MemoryCreateRequest,
    MemoryUpdateRequest,
)


class MemoryService:
    """CRUD, versioned updates, conflict confirmation, and vector sync for memories."""

    def __init__(
        self,
        sync_reconciler: SyncReconciler,
        provenance_service: ProvenanceService,
    ) -> None:
        self.sync_reconciler = sync_reconciler
        self.provenance_service = provenance_service

    def create_memory(self, db: Session, user_id: str, req: MemoryCreateRequest) -> Memory:
        repo = MemoryRepository(db)
        memory = repo.create_memory(
            user_id=user_id,
            category=req.category,
            content=req.content.strip(),
            importance=req.importance,
            confidence=req.confidence,
            status="active",
        )
        ver = repo.add_version(
            memory_id=memory.id,
            branch_id=memory.active_branch_id,
            version_number=1,
            category=memory.category,
            content=memory.content,
            importance=memory.importance,
            confidence=memory.confidence,
            change_reason=req.change_reason,
            change_type="created",
            created_by_user_id=user_id,
        )
        self.provenance_service.record_source(
            db=db,
            memory_id=memory.id,
            version_id=ver.id,
            user_id=user_id,
            source_excerpt="Manual user entry",
        )
        self.sync_reconciler.sync_memory_now(db, memory)
        db.commit()
        db.refresh(memory)
        return memory

    def list_memories(
        self,
        db: Session,
        user_id: str,
        category: str | None = None,
        status: str | None = None,
        search_text: str | None = None,
    ) -> list[Memory]:
        repo = MemoryRepository(db)
        return repo.list_for_user(
            user_id=user_id,
            category=category,
            status=status,
            search_text=search_text,
        )

    def get_memory(self, db: Session, user_id: str, memory_id: str) -> Memory:
        repo = MemoryRepository(db)
        memory = repo.get_by_id_for_user(memory_id, user_id)
        if not memory:
            raise NotFoundError("Memory")
        return memory

    def update_memory(
        self, db: Session, user_id: str, memory_id: str, req: MemoryUpdateRequest
    ) -> Memory:
        repo = MemoryRepository(db)
        memory = repo.get_by_id_for_user(memory_id, user_id)
        if not memory:
            raise NotFoundError("Memory")

        new_category = req.category if req.category is not None else memory.category
        new_content = req.content.strip() if req.content is not None else memory.content
        new_importance = req.importance if req.importance is not None else memory.importance
        new_confidence = req.confidence if req.confidence is not None else memory.confidence

        if (
            new_category == memory.category
            and new_content == memory.content
            and new_importance == memory.importance
            and new_confidence == memory.confidence
        ):
            return memory

        next_version = memory.current_version + 1
        memory.category = new_category
        memory.content = new_content
        memory.importance = new_importance
        memory.confidence = new_confidence
        memory.current_version = next_version
        memory.embedding_status = "pending"
        db.add(memory)
        db.flush()

        repo.add_version(
            memory_id=memory.id,
            branch_id=memory.active_branch_id,
            version_number=next_version,
            category=new_category,
            content=new_content,
            importance=new_importance,
            confidence=new_confidence,
            change_reason=req.change_reason,
            change_type="user_edited",
            created_by_user_id=user_id,
        )
        self.sync_reconciler.sync_memory_now(db, memory)
        db.commit()
        db.refresh(memory)
        return memory

    def delete_memory(self, db: Session, user_id: str, memory_id: str) -> None:
        repo = MemoryRepository(db)
        memory = repo.get_by_id_for_user(memory_id, user_id)
        if not memory:
            raise NotFoundError("Memory")

        memory.status = "deleted"
        memory.embedding_status = "deleted"
        db.add(memory)
        db.flush()

        # Attempt immediate vector removal; on failure SyncReconciler marks failed for cleanup
        self.sync_reconciler.sync_memory_now(db, memory)
        db.commit()

    def resolve_conflict(
        self,
        db: Session,
        user_id: str,
        pending_memory_id: str,
        req: ConflictResolveRequest,
    ) -> Memory:
        repo = MemoryRepository(db)
        pending = repo.get_by_id_for_user(pending_memory_id, user_id)
        if not pending:
            raise NotFoundError("Pending memory")
        if pending.status != "pending_confirmation":
            raise BadRequestError("This memory is not awaiting conflict confirmation")

        reason = req.reason or f"User resolved conflict with action '{req.action}'"

        if req.action == "reject_new":
            pending.status = "deleted"
            pending.conflict_reason = reason
            pending.embedding_status = "deleted"
            db.add(pending)
            self.sync_reconciler.sync_memory_now(db, pending)
            db.commit()
            db.refresh(pending)
            return pending

        if req.action == "keep_both":
            pending.status = "active"
            pending.conflict_reason = reason
            pending.embedding_status = "pending"
            db.add(pending)
            self.sync_reconciler.sync_memory_now(db, pending)
            db.commit()
            db.refresh(pending)
            return pending

        # req.action == "confirm_update"
        if not pending.supersedes_memory_id:
            pending.status = "active"
            db.add(pending)
            self.sync_reconciler.sync_memory_now(db, pending)
            db.commit()
            db.refresh(pending)
            return pending

        target = repo.get_by_id_for_user(pending.supersedes_memory_id, user_id)
        if not target:
            pending.status = "active"
            db.add(pending)
            self.sync_reconciler.sync_memory_now(db, pending)
            db.commit()
            db.refresh(pending)
            return pending

        next_ver = target.current_version + 1
        target.category = pending.category
        target.content = pending.content
        target.importance = max(target.importance, pending.importance)
        target.confidence = pending.confidence
        target.current_version = next_ver
        target.conflict_reason = reason
        target.embedding_status = "pending"
        db.add(target)
        db.flush()

        ver = repo.add_version(
            memory_id=target.id,
            branch_id=target.active_branch_id,
            version_number=next_ver,
            category=target.category,
            content=target.content,
            importance=target.importance,
            confidence=target.confidence,
            change_reason=reason,
            change_type="conflict_resolved",
            created_by_user_id=user_id,
        )
        # Carry provenance from pending memory to the updated target
        pending_sources = repo.list_sources(pending.id)
        for src in pending_sources:
            self.provenance_service.record_source(
                db=db,
                memory_id=target.id,
                version_id=ver.id,
                user_id=user_id,
                conversation_id=src.conversation_id,
                message_id=src.message_id,
                source_excerpt=src.source_excerpt,
                source_timestamp=src.source_timestamp,
            )

        # Mark temporary pending record superseded so it doesn't clutter active memories
        pending.status = "superseded"
        pending.embedding_status = "deleted"
        db.add(pending)

        self.sync_reconciler.sync_memory_now(db, target)
        self.sync_reconciler.sync_memory_now(db, pending)
        db.commit()
        db.refresh(target)
        return target
