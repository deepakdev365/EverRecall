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

HISTORICAL_QUERY_PATTERNS = (
    re.compile(r"\bbefore\b", re.IGNORECASE),
    re.compile(r"\bprevious(ly)?\b", re.IGNORECASE),
    re.compile(r"\bearlier\b", re.IGNORECASE),
    re.compile(r"\bused\s+to\b", re.IGNORECASE),
    re.compile(r"\bin\s+the\s+past\b", re.IGNORECASE),
    re.compile(r"\bpast\b", re.IGNORECASE),
    re.compile(r"\bhistory\b", re.IGNORECASE),
    re.compile(r"\bprior\b", re.IGNORECASE),
    re.compile(r"\bformerly\b", re.IGNORECASE),
    re.compile(r"\boriginally\b", re.IGNORECASE),
    re.compile(r"\bhave\s+i\s+(ever\s+)?(changed|switched|updated|worked|used|learned|studied|built|tried)\b", re.IGNORECASE),
    re.compile(r"\bwhich\s+\w+\s+have\s+i\b", re.IGNORECASE),
    re.compile(r"\bwhat\s+(did|was|were)\s+i\b", re.IGNORECASE),
    re.compile(r"\bchanged\s+my\b", re.IGNORECASE),
)

TEMPORAL_STRIP_WORDS = {
    "before", "previously", "previous", "earlier", "used", "past", "history",
    "prior", "formerly", "originally", "recently", "initially", "first",
    "switched", "changed", "have", "worked", "did", "was", "were",
}

HISTORICAL_CATEGORY_FAMILIES: tuple[set[str], ...] = (
    {"learning", "skill", "decision"},
    {"project", "decision"},
)


def _are_historical_sibling_categories(cat_a: str, cat_b: str) -> bool:
    if cat_a == cat_b:
        return True
    return any(cat_a in fam and cat_b in fam for fam in HISTORICAL_CATEGORY_FAMILIES)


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


def _is_historical_query(query: str) -> bool:
    return any(p.search(query) for p in HISTORICAL_QUERY_PATTERNS)


def _extract_topic_query(query: str) -> str:
    """Strip stopwords and temporal framing words to isolate the topical core."""
    words = re.findall(r"[a-zA-Z0-9_]+", query)
    drop = STOPWORDS | TEMPORAL_STRIP_WORDS
    kept = [w for w in words if w.lower() not in drop and len(w) > 1]
    topic = " ".join(kept).strip()
    return topic if topic else query


def _cosine_dot(vec_a: list[float], vec_b: list[float]) -> float:
    score = sum(a * b for a, b in zip(vec_a, vec_b))
    return max(0.0, min(1.0, float(score)))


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
        historical_mode = include_superseded or _is_historical_query(query)
        # For pure self-identity queries ("Who am I?"), align query semantics with stored name/identity statements
        semantic_query = (
            f"{query} user's name identity"
            if _is_identity_query(query)
            else query
        )
        query_embedding = self.embedding_service.embed_text(semantic_query)
        topic_query = _extract_topic_query(query) if historical_mode else query
        topic_embedding = (
            self.embedding_service.embed_text(topic_query)
            if historical_mode and topic_query.lower() != query.lower()
            else query_embedding
        )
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
            include_superseded=historical_mode,
        )

        # Fallback: include active memories whose vector failed/is pending sync, plus any
        # active memories in historical mode so temporal transitions aren't missed.
        mem_by_id = {m.id: m for m in memories}
        pending_active = repo.list_for_user(
            user_id=user_id,
            category=category,
            status=None if historical_mode else "active",
            limit=100,
        )
        for mem in pending_active:
            if mem.id not in mem_by_id and (historical_mode or mem.embedding_status != "synced"):
                mem_by_id[mem.id] = mem

        accepted: list[RetrievedMemoryEvidence] = []
        rejected: list[RetrievedMemoryEvidence] = []

        kw_filter_lower = keyword_filter.strip().lower() if keyword_filter else None
        conv_title_cache: dict[str, str] = {}

        def _conv_title(conv_id: str | None) -> str | None:
            if not conv_id:
                return None
            if conv_id not in conv_title_cache:
                c = conv_repo.get_by_id_for_user(conv_id, user_id)
                conv_title_cache[conv_id] = c.title if c else "Earlier chat"
            return conv_title_cache[conv_id]

        for mem_id, mem in mem_by_id.items():
            if not historical_mode and mem.status != "active":
                continue
            if category and mem.category != category:
                continue

            hit = hit_map.get(mem_id)
            raw_vec_sim = float(hit["similarity"]) if hit else 0.0
            topic_sim = raw_vec_sim
            if historical_mode and (hit is None or raw_vec_sim < eff_threshold):
                mem_vec = self.embedding_service.embed_text(mem.content)
                raw_vec_sim = max(raw_vec_sim, round(_cosine_dot(query_embedding, mem_vec), 4))
                topic_sim = max(raw_vec_sim, round(_cosine_dot(topic_embedding, mem_vec), 4))

            vec_sim = max(raw_vec_sim, topic_sim) if historical_mode else raw_vec_sim
            kw_overlap = compute_keyword_overlap(query, mem.content)
            composite = round(0.70 * vec_sim + 0.20 * mem.importance + 0.10 * kw_overlap, 4)

            sources = repo.list_sources(mem.id)
            primary_source = sources[0] if sources else None
            src_conv_title = _conv_title(primary_source.conversation_id if primary_source else None)
            mem_origin = "superseded_memory" if mem.status == "superseded" else "active_memory"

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
                        memory_origin=mem_origin,
                        is_historical=mem.status == "superseded",
                        recorded_at=mem.updated_at or mem.created_at,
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
                memory_origin=mem_origin,
                is_historical=mem.status == "superseded",
                recorded_at=mem.updated_at or mem.created_at,
                source_conversation_id=primary_source.conversation_id if primary_source else None,
                source_conversation_title=src_conv_title,
                source_message_id=primary_source.message_id if primary_source else None,
                source_excerpt=primary_source.source_excerpt if primary_source else None,
            )
            if passes_gate:
                accepted.append(ev)
            else:
                rejected.append(ev)

        # In historical mode, attach earlier versions (memory_versions) and topical superseded records
        if historical_mode and accepted:
            accepted_categories = {ev.category for ev in accepted}
            seen_keys = {(ev.memory_id, ev.version_number) for ev in accepted}
            historical_additions: list[RetrievedMemoryEvidence] = []

            for ev in list(accepted):
                versions = repo.list_versions(ev.memory_id)
                sources_by_vid = {
                    s.version_id: s for s in repo.list_sources(ev.memory_id) if s.version_id
                }
                latest_norm = ev.content.strip().lower()
                for ver in versions:
                    key = (ev.memory_id, ver.version_number)
                    if key in seen_keys:
                        continue
                    if ver.content.strip().lower() == latest_norm:
                        seen_keys.add(key)
                        continue
                    seen_keys.add(key)
                    vsrc = sources_by_vid.get(ver.id)
                    v_vec = self.embedding_service.embed_text(ver.content)
                    v_sim = round(
                        max(_cosine_dot(query_embedding, v_vec), _cosine_dot(topic_embedding, v_vec)),
                        4,
                    )
                    historical_additions.append(
                        RetrievedMemoryEvidence(
                            memory_id=ev.memory_id,
                            version_number=ver.version_number,
                            category=ver.category,
                            content=ver.content,
                            status="historical_version",
                            importance=ver.importance,
                            confidence=ver.confidence,
                            vector_similarity=v_sim,
                            keyword_overlap=compute_keyword_overlap(query, ver.content),
                            composite_score=round(0.70 * v_sim + 0.20 * ver.importance, 4),
                            accepted=True,
                            filter_reason=(
                                f"Historical v{ver.version_number} of matched memory ({ver.change_reason})"
                            ),
                            memory_origin="historical_version",
                            is_historical=True,
                            recorded_at=ver.created_at,
                            source_conversation_id=vsrc.conversation_id if vsrc else ev.source_conversation_id,
                            source_conversation_title=(
                                _conv_title(vsrc.conversation_id)
                                if vsrc and vsrc.conversation_id
                                else ev.source_conversation_title
                            ),
                            source_message_id=vsrc.message_id if vsrc else ev.source_message_id,
                            source_excerpt=vsrc.source_excerpt if vsrc else ev.source_excerpt,
                        )
                    )

            # Promote compatible-category timeline siblings in historical mode (include attached historical versions as anchors too)
            anchor_entries: list[tuple[str, list[float]]] = [
                (ev.category, self.embedding_service.embed_text(ev.content))
                for ev in (accepted + historical_additions)
            ]
            promoted_keys: set[tuple[str, int]] = set()
            for _pass in range(2):
                newly_promoted = False
                for rej in list(rejected):
                    key = (rej.memory_id, rej.version_number)
                    if key in seen_keys:
                        continue
                    compatible_vecs = [
                        avec for acat, avec in anchor_entries if _are_historical_sibling_categories(acat, rej.category)
                    ]
                    if not compatible_vecs:
                        continue
                    r_vec = self.embedding_service.embed_text(rej.content)
                    anchor_sim = max(round(_cosine_dot(avec, r_vec), 4) for avec in compatible_vecs)
                    in_skill_family = rej.category in ("learning", "skill", "decision") and any(
                        acat in ("learning", "skill", "decision") for acat, _ in anchor_entries
                    )
                    min_anchor = 0.25 if in_skill_family else (
                        0.40 if any(acat == rej.category for acat, _ in anchor_entries) else 0.26
                    )
                    kw_match = rej.keyword_overlap >= 0.30 and rej.category in ("learning", "skill", "decision", "project")
                    if anchor_sim >= min_anchor or kw_match:
                        seen_keys.add(key)
                        promoted_keys.add(key)
                        newly_promoted = True
                        rej.accepted = True
                        rej.vector_similarity = max(rej.vector_similarity, anchor_sim)
                        rej.composite_score = round(
                            0.70 * rej.vector_similarity + 0.20 * rej.importance + 0.10 * rej.keyword_overlap,
                            4,
                        )
                        rej.filter_reason = (
                            f"Timeline sibling in compatible category '{rej.category}' "
                            f"(anchor_sim={anchor_sim:.2f}, kw={rej.keyword_overlap:.2f})"
                        )
                        historical_additions.append(rej)
                        anchor_entries.append((rej.category, r_vec))
                if not newly_promoted:
                    break

            if promoted_keys:
                rejected = [r for r in rejected if (r.memory_id, r.version_number) not in promoted_keys]

            # Also check any superseded memories in compatible categories whose similarity wasn't above threshold earlier
            for sup in repo.list_superseded_for_user(user_id):
                if category and sup.category != category:
                    continue
                if not any(_are_historical_sibling_categories(acat, sup.category) for acat in accepted_categories):
                    continue
                key = (sup.id, sup.current_version)
                if key in seen_keys:
                    continue
                s_vec = self.embedding_service.embed_text(sup.content)
                s_sim = round(
                    max(_cosine_dot(query_embedding, s_vec), _cosine_dot(topic_embedding, s_vec)),
                    4,
                )
                compatible_vecs = [
                    avec for acat, avec in anchor_entries if _are_historical_sibling_categories(acat, sup.category)
                ]
                anchor_sim = max(round(_cosine_dot(avec, s_vec), 4) for avec in compatible_vecs) if compatible_vecs else 0.0
                if s_sim < 0.15 and anchor_sim < 0.25:
                    continue
                best_sim = max(s_sim, anchor_sim)
                seen_keys.add(key)
                ssrc = repo.list_sources(sup.id)
                primary_ssrc = ssrc[0] if ssrc else None
                historical_additions.append(
                    RetrievedMemoryEvidence(
                        memory_id=sup.id,
                        version_number=sup.current_version,
                        category=sup.category,
                        content=sup.content,
                        status=sup.status,
                        importance=sup.importance,
                        confidence=sup.confidence,
                        vector_similarity=best_sim,
                        keyword_overlap=compute_keyword_overlap(query, sup.content),
                        composite_score=round(0.70 * best_sim + 0.20 * sup.importance, 4),
                        accepted=True,
                        filter_reason=(
                            f"Superseded record in compatible category '{sup.category}' (sim={best_sim:.2f})"
                        ),
                        memory_origin="superseded_memory",
                        is_historical=True,
                        recorded_at=sup.updated_at or sup.created_at,
                        source_conversation_id=primary_ssrc.conversation_id if primary_ssrc else None,
                        source_conversation_title=_conv_title(
                            primary_ssrc.conversation_id if primary_ssrc else None
                        ),
                        source_message_id=primary_ssrc.message_id if primary_ssrc else None,
                        source_excerpt=primary_ssrc.source_excerpt if primary_ssrc else None,
                    )
                )

            accepted.extend(historical_additions)

        effective_limit = max(eff_top_k, 8) if historical_mode else eff_top_k
        accepted.sort(key=lambda x: x.composite_score, reverse=True)
        if len(accepted) > effective_limit:
            overflow = accepted[effective_limit:]
            for item in overflow:
                item.accepted = False
                item.filter_reason = f"Ranked outside top_k={effective_limit}"
                rejected.append(item)
            accepted = accepted[:effective_limit]

        if historical_mode and len(accepted) > 1:
            accepted.sort(
                key=lambda x: (
                    x.recorded_at.timestamp() if x.recorded_at is not None else 0.0,
                    x.version_number,
                )
            )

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
            historical_query_detected=historical_mode,
            results=accepted,
            rejected_candidates=rejected[:10],
            reconstructed_context=reconstructed_context,
        )
