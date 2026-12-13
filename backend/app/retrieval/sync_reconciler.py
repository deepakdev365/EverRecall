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
    """Keeps ChromaDB vector index consistent with MySQL primary truth."""

    def __init__(
        self,
        embedding_service: EmbeddingService,
        vector_store: VectorStore,
    ) -> None:
        self.embedding_service = embedding_service
        self.vector_store = vector_store

    def sync_memory_now(self, db: Session, memory: Memory) -> bool:
        """Attempt immediate vector upsert or delete; never throws on sync error,
        recording failure state in MySQL for later reconciliation."""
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
        repo = MemoryRepository(db)
        candidates = repo.list_needing_sync(user_id=user_id)
        reindexed = 0
        deleted_cleaned = 0
        failed = 0
        details: list[str] = []

        for mem in candidates:
            if mem.status == "deleted":
                try:
                    self.vector_store.delete_memory(mem.id)
                    mem.embedding_status = "synced_deleted"
                    mem.sync_error = None
                    mem.last_synced_at = datetime.now(timezone.utc)
                    deleted_cleaned += 1
                    details.append(f"Removed orphan vector for deleted memory {mem.id}")
                except Exception as exc:
                    mem.embedding_status = "failed"
                    mem.sync_error = str(exc)[:1000]
                    failed += 1
                    details.append(f"Failed deleting vector for {mem.id}: {exc}")
            else:
                ok = self.sync_memory_now(db, mem)
                if ok:
                    reindexed += 1
                    details.append(f"Re-indexed memory {mem.id} (v{mem.current_version})")
                else:
                    failed += 1
                    details.append(f"Failed re-indexing memory {mem.id}: {mem.sync_error}")

        db.commit()
        return SyncReconcileResponse(
            checked_count=len(candidates),
            reindexed_count=reindexed,
            deleted_vectors_cleaned=deleted_cleaned,
            failed_count=failed,
            details=details,
        )
