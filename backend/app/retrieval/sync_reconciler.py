from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.entities import Memory
from app.repositories.memory_repo import MemoryRepository
from app.retrieval.embeddings import EmbeddingService
from app.retrieval.vector_store import VectorStore
from app.schemas.retrieval import SyncReconcileResponse

logger = get_logger(__name__)


class SyncReconciler:
    """Two-way reconciliation keeping ChromaDB consistent with SQLite primary truth."""

    def __init__(
        self,
        embedding_service: EmbeddingService,
        vector_store: VectorStore,
    ) -> None:
        self.embedding_service = embedding_service
        self.vector_store = vector_store

    def sync_memory_now(self, db: Session, memory: Memory) -> bool:
        """Attempt immediate vector upsert or delete; never throws on sync error,
        recording failure state in SQLite for later reconciliation."""
        try:
            if memory.status in ("deleted", "superseded"):
                self.vector_store.delete_memory(memory.id)
                memory.embedding_status = "synced" if memory.status == "superseded" else "deleted"
                memory.sync_error = None
                memory.last_synced_at = datetime.now(timezone.utc)
                db.add(memory)
                db.flush()
                return True

            embedding = self.embedding_service.embed_text(memory.content)
            vector_id = self.vector_store.upsert_memory(
                memory_id=memory.id,
                user_id=memory.user_id,
                category=memory.category,
                status=memory.status,
                version=memory.current_version,
                content=memory.content,
                embedding=embedding,
            )
            memory.vector_id = vector_id
            memory.embedding_model = self.embedding_service.model_name
            memory.embedding_status = "synced"
            memory.sync_error = None
            memory.last_synced_at = datetime.now(timezone.utc)
            db.add(memory)
            db.flush()
            return True
        except Exception as exc:
            logger.error("Vector sync failed for memory %s: %s", memory.id, exc)
            memory.embedding_status = "failed"
            memory.sync_error = str(exc)[:1000]
            db.add(memory)
            db.flush()
            return False

    def reconcile_user_memories(self, db: Session, user_id: str) -> SyncReconcileResponse:
        """Compare all SQLite memories with ChromaDB vectors for user_id, re-index missing/failed,
        and purge orphan vectors from deleted/superseded entries."""
        repo = MemoryRepository(db)
        all_non_deleted = repo.list_for_user(user_id=user_id, limit=1000)
        active_ids = {m.id for m in all_non_deleted if m.status == "active"}

        existing_chroma_map = self.vector_store.list_user_vector_ids(user_id)
        reindexed = 0
        deleted_cleaned = 0
        failed = 0
        details: list[str] = []

        # 1. Ensure every active SQLite memory exists and is synced in ChromaDB
        checked_ids: set[str] = set()
        for mem in all_non_deleted:
            checked_ids.add(mem.id)
            if mem.status == "active":
                missing_in_chroma = mem.id not in existing_chroma_map
                needs_model_update = (
                    mem.embedding_model is not None
                    and mem.embedding_model != self.embedding_service.model_name
                )
                if mem.embedding_status != "synced" or missing_in_chroma or needs_model_update:
                    ok = self.sync_memory_now(db, mem)
                    if ok:
                        reindexed += 1
                        details.append(f"Indexed active memory {mem.id} (v{mem.current_version})")
                    else:
                        failed += 1
                        details.append(f"Failed indexing memory {mem.id}: {mem.sync_error}")
            elif mem.status in ("superseded", "deleted") and mem.id in existing_chroma_map:
                try:
                    self.vector_store.delete_memory(mem.id)
                    mem.embedding_status = "synced" if mem.status == "superseded" else "deleted"
                    mem.sync_error = None
                    mem.last_synced_at = datetime.now(timezone.utc)
                    deleted_cleaned += 1
                    details.append(f"Removed vector for {mem.status} memory {mem.id}")
                except Exception as exc:
                    failed += 1
                    details.append(f"Failed removing vector for {mem.id}: {exc}")

        # 2. Clean up any pending-deleted rows or orphan ChromaDB vectors not active in SQLite
        orphan_vector_ids = [
            vec_id for mem_id, vec_id in existing_chroma_map.items() if mem_id not in active_ids
        ]
        if orphan_vector_ids:
            try:
                self.vector_store.delete_vector_ids(orphan_vector_ids)
                deleted_cleaned += len(orphan_vector_ids)
                details.append(f"Purged {len(orphan_vector_ids)} orphan vector(s) from ChromaDB")
            except Exception as exc:
                failed += len(orphan_vector_ids)
                details.append(f"Failed purging orphan vectors: {exc}")

        for mem in repo.list_needing_sync(user_id=user_id):
            if mem.status == "deleted" and mem.id not in checked_ids:
                mem.embedding_status = "synced_deleted"
                mem.sync_error = None
                mem.last_synced_at = datetime.now(timezone.utc)
                db.add(mem)

        db.commit()
        return SyncReconcileResponse(
            checked_count=len(all_non_deleted) + len(orphan_vector_ids),
            reindexed_count=reindexed,
            deleted_vectors_cleaned=deleted_cleaned,
            failed_count=failed,
            details=details,
        )
