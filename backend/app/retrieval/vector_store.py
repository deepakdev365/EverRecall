from pathlib import Path
from threading import Lock
from typing import Any

import chromadb

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class VectorStore:
    """ChromaDB persistent vector store treating ChromaDB strictly as a searchable index."""

    _clients: dict[str, chromadb.ClientAPI] = {}
    _lock = Lock()

    def __init__(
        self,
        persist_directory: str | None = None,
        collection_name: str | None = None,
    ) -> None:
        settings = get_settings()
        self.persist_directory = persist_directory or settings.chroma_persist_directory
        self.collection_name = collection_name or settings.chroma_collection_name

    def _get_client(self) -> chromadb.ClientAPI:
        Path(self.persist_directory).mkdir(parents=True, exist_ok=True)
        with self._lock:
            if self.persist_directory not in self._clients:
                self._clients[self.persist_directory] = chromadb.PersistentClient(
                    path=self.persist_directory
                )
            return self._clients[self.persist_directory]

    def _get_collection(self):
        client = self._get_client()
        return client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert_memory(
        self,
        memory_id: str,
        user_id: str,
        category: str,
        status: str,
        version: int,
        content: str,
        embedding: list[float],
    ) -> str:
        collection = self._get_collection()
        vector_id = f"mem_{memory_id}"
        collection.upsert(
            ids=[vector_id],
            embeddings=[embedding],
            documents=[content],
            metadatas=[
                {
                    "memory_id": memory_id,
                    "user_id": user_id,
                    "category": category,
                    "status": status,
                    "version": int(version),
                }
            ],
        )
        return vector_id

    def delete_memory(self, memory_id: str) -> None:
        collection = self._get_collection()
        vector_id = f"mem_{memory_id}"
        try:
            collection.delete(ids=[vector_id])
        except Exception as exc:
            logger.warning("Failed deleting vector %s from ChromaDB: %s", vector_id, exc)
            raise

    def list_user_vector_ids(self, user_id: str) -> dict[str, str]:
        """Return mapping {memory_id: vector_id} currently indexed in ChromaDB for user_id."""
        collection = self._get_collection()
        if collection.count() == 0:
            return {}
        data = collection.get(where={"user_id": user_id}, include=["metadatas"])
        ids = data.get("ids") or []
        metas = data.get("metadatas") or []
        mapping: dict[str, str] = {}
        for idx, vec_id in enumerate(ids):
            meta = metas[idx] if idx < len(metas) and metas[idx] else {}
            mem_id = str(meta.get("memory_id") or vec_id.replace("mem_", "", 1))
            mapping[mem_id] = vec_id
        return mapping

    def delete_vector_ids(self, vector_ids: list[str]) -> None:
        if not vector_ids:
            return
        collection = self._get_collection()
        collection.delete(ids=vector_ids)

    def query_user_memories(
        self,
        user_id: str,
        query_embedding: list[float],
        n_results: int = 15,
        category: str | None = None,
    ) -> list[dict[str, Any]]:
        collection = self._get_collection()
        total_count = collection.count()
        if total_count == 0:
            return []

        where_filter: dict[str, Any]
        if category:
            where_filter = {"$and": [{"user_id": user_id}, {"category": category}]}
        else:
            where_filter = {"user_id": user_id}

        effective_n = min(max(1, n_results), total_count)
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=effective_n,
            where=where_filter,
            include=["metadatas", "distances", "documents"],
        )

        ids = (results.get("ids") or [[]])[0]
        metadatas = (results.get("metadatas") or [[]])[0]
        distances = (results.get("distances") or [[]])[0]

        hits: list[dict[str, Any]] = []
        for idx, vector_id in enumerate(ids):
            meta = metadatas[idx] if idx < len(metadatas) else {}
            distance = float(distances[idx]) if idx < len(distances) else 1.0
            # Cosine distance in [0, 2]; similarity = max(0, 1 - distance)
            similarity = max(0.0, min(1.0, 1.0 - distance))
            memory_id = str(meta.get("memory_id") or vector_id.replace("mem_", "", 1))
            hits.append(
                {
                    "vector_id": vector_id,
                    "memory_id": memory_id,
                    "distance": distance,
                    "similarity": round(similarity, 4),
                    "metadata": meta,
                }
            )
        return hits

    def health_check(self) -> tuple[bool, int, str | None]:
        try:
            collection = self._get_collection()
            return True, collection.count(), None
        except Exception as exc:
            return False, 0, str(exc)


def get_vector_store() -> VectorStore:
    return VectorStore()
