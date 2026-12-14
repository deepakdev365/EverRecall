from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequestError, NotFoundError
from app.llm.base import BaseLLMProvider
from app.memory_engine.conflict_resolver import ConflictResolver
from app.memory_engine.extractor import MemoryExtractor
from app.models.entities import Memory, MemorySource, User
from app.provenance.provenance_service import ProvenanceService
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.memory_repo import MemoryRepository
from app.retrieval.sync_reconciler import SyncReconciler
from app.schemas.memory import (
    BackfillResponse,
    ConflictResolveRequest,
    MemoryCreateRequest,
    MemoryResponse,
    MemoryUpdateRequest,
)


class MemoryService:
    """CRUD, versioned updates, conflict confirmation, backfill, and vector sync for memories."""

    def __init__(
        self,
        sync_reconciler: SyncReconciler,
        provenance_service: ProvenanceService,
    ) -> None:
        self.sync_reconciler = sync_reconciler
        self.provenance_service = provenance_service

    def to_response(self, db: Session, user_id: str, memory: Memory) -> MemoryResponse:
        return self.to_responses(db, user_id, [memory])[0]

    def to_responses(
        self, db: Session, user_id: str, memories: list[Memory]
    ) -> list[MemoryResponse]:
        if not memories:
            return []
        mem_repo = MemoryRepository(db)
        conv_repo = ConversationRepository(db)
        conv_title_cache: dict[str, str] = {}
        results: list[MemoryResponse] = []

        for mem in memories:
            sources = mem_repo.list_sources(mem.id)
            primary = sources[0] if sources else None
            conv_title = None
            if primary and primary.conversation_id:
                if primary.conversation_id not in conv_title_cache:
                    c = conv_repo.get_by_id_for_user(primary.conversation_id, user_id)
                    conv_title_cache[primary.conversation_id] = c.title if c else "Deleted conversation"
                conv_title = conv_title_cache[primary.conversation_id]

            base = MemoryResponse.model_validate(mem)
            base.source_conversation_id = primary.conversation_id if primary else None
            base.source_conversation_title = conv_title
            base.source_message_id = primary.message_id if primary else None
            base.source_excerpt = primary.source_excerpt if primary else None
            results.append(base)
        return results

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

        pending.status = "superseded"
        pending.embedding_status = "deleted"
        db.add(pending)

        self.sync_reconciler.sync_memory_now(db, target)
        self.sync_reconciler.sync_memory_now(db, pending)
        db.commit()
        db.refresh(target)
        return target

    def backfill_user_conversations(
        self,
        db: Session,
        user: User,
        extractor: MemoryExtractor,
        conflict_resolver: ConflictResolver,
        llm_provider: BaseLLMProvider,
        model: str | None = None,
    ) -> BackfillResponse:
        """Safely scan historical user messages that have not yet produced a memory source record."""
        conv_repo = ConversationRepository(db)
        convs = conv_repo.list_for_user(user.id, limit=200)

        sourced_msg_ids = set(
            db.scalars(
                select(MemorySource.message_id).where(
                    MemorySource.user_id == user.id,
                    MemorySource.message_id.is_not(None),
                )
            ).all()
        )

        messages_scanned = 0
        created = 0
        updated = 0
        pending = 0
        errors: list[str] = []

        for conv in convs:
            msgs = conv_repo.list_messages(conv.id, user.id)
            for msg in msgs:
                # Never extract unconfirmed assistant statements
                if msg.role != "user":
                    continue
                if msg.id in sourced_msg_ids:
                    continue
                if extractor.should_skip_message(msg.content):
                    continue

                messages_scanned += 1
                candidates, err = extractor.extract_with_status(
                    msg.content, llm_provider=llm_provider, model=model
                )
                if err:
                    errors.append(f"Message {msg.id}: {err}")
                    continue

                for candidate in candidates:
                    _, outcome = conflict_resolver.ingest_extracted_memory(
                        db=db,
                        user_id=user.id,
                        candidate=candidate,
                        conversation_id=conv.id,
                        message_id=msg.id,
                        source_excerpt=msg.content,
                        source_timestamp=msg.created_at,
                        llm_provider=llm_provider,
                        model=model,
                    )
                    if outcome == "created":
                        created += 1
                    elif outcome == "updated":
                        updated += 1
                    elif outcome == "pending_confirmation":
                        pending += 1

        db.commit()
        return BackfillResponse(
            conversations_scanned=len(convs),
            messages_scanned=messages_scanned,
            memories_created=created,
            memories_updated=updated,
            pending_conflicts=pending,
            errors=errors,
        )
