import re
import time

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.memory_repo import MemoryRepository
from app.retrieval.embeddings import EmbeddingService
from app.retrieval.vector_store import VectorStore
from app.schemas.retrieval import MemorySearchResponse, RetrievedMemoryEvidence

logger = get_logger(__name__)

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "am", "be", "to", "of",
    "and", "or", "in", "on", "at", "for", "with", "about", "what", "which",
    "who", "where", "when", "why", "how", "do", "does", "did", "my", "me", "i",
    "you", "your", "it", "this", "that", "tell", "can", "could", "would",
}

IDENTITY_QUERY_PATTERNS = (
    re.compile(r"\bwho\s+am\s+i\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+is\s+my\s+name\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+name\b", re.IGNORECASE),
    re.compile(r"\bremind\s+me\s+of\s+my\s+name\b", re.IGNORECASE),
    re.compile(r"\bdo\s+you\s+know\s+my\s+name\b", re.IGNORECASE),
)


def _tokenize(text: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9_]+", text.lower()))
    return {t for t in tokens if t not in STOPWORDS and len(t) > 1}


def compute_keyword_overlap(query: str, content: str) -> float:
    q_tokens = _tokenize(query)
    c_tokens = _tokenize(content)
    if not q_tokens or not c_tokens:
        return 0.0
    overlap = len(q_tokens & c_tokens)
    return round(overlap / len(q_tokens), 4)


def _is_identity_query(query: str) -> bool:
    return any(p.search(query) for p in IDENTITY_QUERY_PATTERNS)


class RetrievalService:
    """Hybrid semantic + metadata + keyword retrieval backed by ChromaDB and SQLite."""

    def __init__(
        self,
        embedding_service: EmbeddingService,
        vector_store: VectorStore,
    ) -> None:
        self.embedding_service = embedding_service
        self.vector_store = vector_store

    def search_memories(
        self,
        db: Session,
        user_id: str,
        query: str,
        top_k: int | None = None,
        similarity_threshold: float | None = None,
        category: str | None = None,
        keyword_filter: str | None = None,
        include_superseded: bool = False,
    ) -> MemorySearchResponse:
        settings = get_settings()
        eff_top_k = top_k or settings.default_top_k
        eff_threshold = (
            similarity_threshold
            if similarity_threshold is not None
            else settings.default_similarity_threshold
        )

        started = time.perf_counter()
        embed_start = time.perf_counter()
        # For pure self-identity queries ("Who am I?"), align query semantics with stored name/identity statements
        semantic_query = (
            f"{query} user's name identity"
            if _is_identity_query(query)
            else query
        )
        query_embedding = self.embedding_service.embed_text(semantic_query)
        embed_ms = round((time.perf_counter() - embed_start) * 1000, 2)

        vec_start = time.perf_counter()
        raw_hits = self.vector_store.query_user_memories(
            user_id=user_id,
            query_embedding=query_embedding,
            n_results=max(eff_top_k * 4, 20),
            category=category,
        )
        vec_ms = round((time.perf_counter() - vec_start) * 1000, 2)

        db_start = time.perf_counter()
        repo = MemoryRepository(db)
        conv_repo = ConversationRepository(db)
        hit_map = {h["memory_id"]: h for h in raw_hits}
        memories = repo.get_many_by_ids_for_user(
            memory_ids=list(hit_map.keys()),
            user_id=user_id,
            include_superseded=include_superseded,
        )

        # Fallback: include active memories whose vector failed/is pending sync so SQLite truth isn't lost
        mem_by_id = {m.id: m for m in memories}
        pending_active = repo.list_for_user(
            user_id=user_id,
            category=category,
            status=None if include_superseded else "active",
            limit=100,
        )
        for mem in pending_active:
            if mem.id not in mem_by_id and mem.embedding_status != "synced":
                mem_by_id[mem.id] = mem

        accepted: list[RetrievedMemoryEvidence] = []
        rejected: list[RetrievedMemoryEvidence] = []

        kw_filter_lower = keyword_filter.strip().lower() if keyword_filter else None
        conv_title_cache: dict[str, str] = {}

        for mem_id, mem in mem_by_id.items():
            if not include_superseded and mem.status != "active":
                continue
            if category and mem.category != category:
                continue

            hit = hit_map.get(mem_id)
            vec_sim = float(hit["similarity"]) if hit else 0.0
            kw_overlap = compute_keyword_overlap(query, mem.content)

            composite = round(0.70 * vec_sim + 0.20 * mem.importance + 0.10 * kw_overlap, 4)

            sources = repo.list_sources(mem.id)
            primary_source = sources[0] if sources else None
            src_conv_title = None
            if primary_source and primary_source.conversation_id:
                if primary_source.conversation_id not in conv_title_cache:
                    c = conv_repo.get_by_id_for_user(primary_source.conversation_id, user_id)
                    conv_title_cache[primary_source.conversation_id] = c.title if c else "Earlier chat"
                src_conv_title = conv_title_cache[primary_source.conversation_id]

            if kw_filter_lower and kw_filter_lower not in mem.content.lower():
                rejected.append(
                    RetrievedMemoryEvidence(
                        memory_id=mem.id,
                        version_number=mem.current_version,
                        category=mem.category,
                        content=mem.content,
                        status=mem.status,
                        importance=mem.importance,
                        confidence=mem.confidence,
                        vector_similarity=vec_sim,
                        keyword_overlap=kw_overlap,
                        composite_score=composite,
                        accepted=False,
                        filter_reason=f"Excluded by keyword filter '{keyword_filter}'",
                        source_conversation_id=primary_source.conversation_id if primary_source else None,
                        source_conversation_title=src_conv_title,
                        source_message_id=primary_source.message_id if primary_source else None,
                        source_excerpt=primary_source.source_excerpt if primary_source else None,
                    )
                )
                continue

            # Relevance gate: primary cosine similarity >= threshold, OR strong composite score above minimum vector floor
            min_vec_floor = max(0.18, round(eff_threshold * 0.72, 4))
            passes_semantic = vec_sim >= eff_threshold
            passes_composite = vec_sim >= min_vec_floor and composite >= (eff_threshold + 0.10)
            passes_unsynced = mem.embedding_status != "synced" and kw_overlap >= 0.4
            passes_gate = passes_semantic or passes_composite or passes_unsynced

            if passes_semantic:
                reason = f"Vector similarity {vec_sim:.2f} >= threshold {eff_threshold:.2f}"
            elif passes_composite:
                reason = (
                    f"Composite relevance {composite:.2f} (sim={vec_sim:.2f} >= floor {min_vec_floor:.2f})"
                )
            elif passes_unsynced:
                reason = f"Fallback lexical match ({kw_overlap:.2f}) while vector sync={mem.embedding_status}"
            else:
                reason = f"Below similarity threshold ({vec_sim:.2f} < {eff_threshold:.2f})"

            ev = RetrievedMemoryEvidence(
                memory_id=mem.id,
                version_number=mem.current_version,
                category=mem.category,
                content=mem.content,
                status=mem.status,
                importance=mem.importance,
                confidence=mem.confidence,
                vector_similarity=vec_sim,
                keyword_overlap=kw_overlap,
                composite_score=composite,
                accepted=passes_gate,
                filter_reason=reason,
                source_conversation_id=primary_source.conversation_id if primary_source else None,
                source_conversation_title=src_conv_title,
                source_message_id=primary_source.message_id if primary_source else None,
                source_excerpt=primary_source.source_excerpt if primary_source else None,
            )
            if passes_gate:
                accepted.append(ev)
            else:
                rejected.append(ev)

        accepted.sort(key=lambda x: x.composite_score, reverse=True)
        if len(accepted) > eff_top_k:
            overflow = accepted[eff_top_k:]
            for item in overflow:
                item.accepted = False
                item.filter_reason = f"Ranked outside top_k={eff_top_k}"
                rejected.append(item)
            accepted = accepted[:eff_top_k]

        rejected.sort(key=lambda x: x.composite_score, reverse=True)
        db_ms = round((time.perf_counter() - db_start) * 1000, 2)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)

        logger.info(
            "Retrieval completed",
            extra={
                "extra_data": {
                    "query": query[:120],
                    "accepted_ids": [a.memory_id for a in accepted],
                    "accepted_sims": [a.vector_similarity for a in accepted],
                    "rejected_count": len(rejected),
                    "embed_ms": embed_ms,
                    "vector_ms": vec_ms,
                    "db_ms": db_ms,
                    "total_ms": elapsed_ms,
                }
            },
        )

        context_lines = [
            f"- [{ev.category} | {ev.source_conversation_title or 'saved memory'} | sim={ev.vector_similarity:.2f}] {ev.content}"
            for ev in accepted
        ]
        reconstructed_context = "\n".join(context_lines) if context_lines else ""

        return MemorySearchResponse(
            query=query,
            top_k=eff_top_k,
            similarity_threshold=eff_threshold,
            retrieval_latency_ms=elapsed_ms,
            results=accepted,
            rejected_candidates=rejected[:10],
            reconstructed_context=reconstructed_context,
        )
