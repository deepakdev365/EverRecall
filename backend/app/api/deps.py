from fastapi import Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.llm.base import BaseLLMProvider
from app.llm.groq_provider import get_llm_provider
from app.llm.registry import ProviderRegistry
from app.memory_engine.conflict_resolver import ConflictResolver
from app.memory_engine.context_builder import ContextBuilder
from app.memory_engine.extractor import MemoryExtractor
from app.models.entities import User
from app.provenance.provenance_service import ProvenanceService
from app.retrieval.embeddings import EmbeddingService, get_embedding_service
from app.retrieval.retrieval_service import RetrievalService
from app.retrieval.sync_reconciler import SyncReconciler
from app.retrieval.vector_store import VectorStore, get_vector_store
from app.services.chat_service import ChatService
from app.services.comparison_service import ComparisonService
from app.services.conversation_service import ConversationService
from app.services.memory_service import MemoryService
from app.services.poc_workspace import ensure_poc_user
from app.versioning.version_service import VersioningService


def get_current_user(db: Session = Depends(get_db)) -> User:
    """Single-user POC workspace dependency (no login or JWT required)."""
    return ensure_poc_user(db)


def get_llm() -> BaseLLMProvider | None:
    """Optional override hook for tests; production resolves via ProviderRegistry."""
    return None


def get_provider_registry(
    llm_override: BaseLLMProvider | None = Depends(get_llm),
) -> ProviderRegistry:
    return ProviderRegistry(override_provider=llm_override)


def get_embeddings() -> EmbeddingService:
    return get_embedding_service()


def get_vectors() -> VectorStore:
    return get_vector_store()


def get_sync_reconciler(
    embeddings: EmbeddingService = Depends(get_embeddings),
    vectors: VectorStore = Depends(get_vectors),
) -> SyncReconciler:
    return SyncReconciler(embedding_service=embeddings, vector_store=vectors)


def get_provenance_service() -> ProvenanceService:
    return ProvenanceService()


def get_retrieval_service(
    embeddings: EmbeddingService = Depends(get_embeddings),
    vectors: VectorStore = Depends(get_vectors),
) -> RetrievalService:
    return RetrievalService(embedding_service=embeddings, vector_store=vectors)


def get_versioning_service(
    reconciler: SyncReconciler = Depends(get_sync_reconciler),
) -> VersioningService:
    return VersioningService(sync_reconciler=reconciler)


def get_memory_service(
    reconciler: SyncReconciler = Depends(get_sync_reconciler),
    provenance: ProvenanceService = Depends(get_provenance_service),
) -> MemoryService:
    return MemoryService(sync_reconciler=reconciler, provenance_service=provenance)


def get_conversation_service() -> ConversationService:
    return ConversationService()


def get_comparison_service(
    registry: ProviderRegistry = Depends(get_provider_registry),
    retrieval: RetrievalService = Depends(get_retrieval_service),
    embeddings: EmbeddingService = Depends(get_embeddings),
    vectors: VectorStore = Depends(get_vectors),
    reconciler: SyncReconciler = Depends(get_sync_reconciler),
    provenance: ProvenanceService = Depends(get_provenance_service),
) -> ComparisonService:
    fallback_llm = get_llm_provider()
    extractor = MemoryExtractor(llm_provider=fallback_llm)
    conflict_resolver = ConflictResolver(
        llm_provider=fallback_llm,
        embedding_service=embeddings,
        vector_store=vectors,
        sync_reconciler=reconciler,
        provenance_service=provenance,
    )
    return ComparisonService(
        provider_registry=registry,
        retrieval_service=retrieval,
        context_builder=ContextBuilder(),
        sync_reconciler=reconciler,
        provenance_service=provenance,
        extractor=extractor,
        conflict_resolver=conflict_resolver,
    )


def get_chat_service(
    registry: ProviderRegistry = Depends(get_provider_registry),
    retrieval: RetrievalService = Depends(get_retrieval_service),
    embeddings: EmbeddingService = Depends(get_embeddings),
    vectors: VectorStore = Depends(get_vectors),
    reconciler: SyncReconciler = Depends(get_sync_reconciler),
    provenance: ProvenanceService = Depends(get_provenance_service),
    memory_service: MemoryService = Depends(get_memory_service),
) -> ChatService:
    fallback_llm = get_llm_provider()
    extractor = MemoryExtractor(llm_provider=fallback_llm)
    conflict_resolver = ConflictResolver(
        llm_provider=fallback_llm,
        embedding_service=embeddings,
        vector_store=vectors,
        sync_reconciler=reconciler,
        provenance_service=provenance,
    )
    return ChatService(
        provider_registry=registry,
        retrieval_service=retrieval,
        context_builder=ContextBuilder(),
        extractor=extractor,
        conflict_resolver=conflict_resolver,
        memory_service=memory_service,
    )
