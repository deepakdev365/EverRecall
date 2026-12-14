import json
import re

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.core.logging import get_logger
from app.core.security import sanitize_untrusted_memory_text
from app.llm.base import BaseLLMProvider, LLMMessage
from app.models.entities import Memory
from app.provenance.provenance_service import ProvenanceService
from app.repositories.memory_repo import MemoryRepository
from app.retrieval.embeddings import EmbeddingService
from app.retrieval.sync_reconciler import SyncReconciler
from app.retrieval.vector_store import VectorStore
from app.schemas.memory import ConflictAnalysisOutput, ExtractedMemoryItem

logger = get_logger(__name__)

CONFLICT_SYSTEM_PROMPT = """You are EverRecall's memory conflict & evolution analyzer.
Compare an existing stored memory with a newly extracted candidate memory.
Return STRICT JSON:
{
  "relationship": "new" | "duplicate" | "update" | "contradiction" | "uncertain",
  "reason": "short explanation",
  "confidence": 0.0 to 1.0,
  "merged_content": "updated canonical statement if relationship is update, else null"
}

Guidance:
- "duplicate": expresses the exact same fact in slightly different words.
- "update": clearly replaces or updates an existing single-valued attribute or current state (e.g., name changed "Bob" -> "Alice now", "learning Java" -> "switched to Python", project status updated, or explicit correction). Use high confidence (>= 0.85) for clear current-state replacements.
- "contradiction": incompatible claims where it is genuinely unclear which one the user intends as current.
- "uncertain": ambiguous overlap where user confirmation is safer.
- "new": separate, non-conflicting fact that should coexist (e.g., user's name vs user's school)."""


def _parse_conflict_json(raw_text: str) -> ConflictAnalysisOutput | None:
    try:
        cleaned = raw_text.strip()
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            cleaned = match.group(0)
        return ConflictAnalysisOutput.model_validate(json.loads(cleaned))
    except (json.JSONDecodeError, ValidationError, ValueError):
        return None


def _heuristic_conflict_check(existing: Memory, candidate: ExtractedMemoryItem, similarity: float) -> ConflictAnalysisOutput:
    """Deterministic fallback when LLM is unavailable for conflict classification."""
    old_norm = existing.content.strip().lower()
    new_norm = candidate.content.strip().lower()
    if old_norm == new_norm or similarity >= 0.93:
        return ConflictAnalysisOutput(
            relationship="duplicate",
            reason=f"Near-duplicate content (similarity={similarity:.2f})",
            confidence=0.92,
        )

    switch_markers = (
        "switched", "moved to", "instead of", "no longer", "replaced",
        "upgraded to", "changed to", "now", "updated to",
    )
    if any(marker in new_norm for marker in switch_markers) and existing.category == candidate.category:
        return ConflictAnalysisOutput(
            relationship="update",
            reason=f"Detected explicit transition marker in same category '{existing.category}'",
            confidence=0.85,
            merged_content=candidate.content,
        )

    # Explicit name replacement heuristic ("The user is named Bob" vs "The user's name is Alice")
    if ("name" in old_norm and "name" in new_norm) and existing.category == candidate.category:
        return ConflictAnalysisOutput(
            relationship="update",
            reason="Detected updated user name",
            confidence=0.90,
            merged_content=candidate.content,
        )

    if existing.category == candidate.category and similarity >= 0.68:
        return ConflictAnalysisOutput(
            relationship="uncertain",
            reason=f"High semantic overlap ({similarity:.2f}) in category '{existing.category}'; user confirmation advised",
            confidence=0.65,
        )

    return ConflictAnalysisOutput(
        relationship="new",
        reason="Distinct memory fact",
        confidence=0.85,
    )


class ConflictResolver:
    """Detects semantic conflicts against existing active memories and preserves version history."""

    def __init__(
        self,
        llm_provider: BaseLLMProvider,
        embedding_service: EmbeddingService,
        vector_store: VectorStore,
        sync_reconciler: SyncReconciler,
        provenance_service: ProvenanceService,
    ) -> None:
        self.llm_provider = llm_provider
        self.embedding_service = embedding_service
        self.vector_store = vector_store
        self.sync_reconciler = sync_reconciler
        self.provenance_service = provenance_service

    def _analyze_relationship(
        self,
        existing: Memory,
        candidate: ExtractedMemoryItem,
        similarity: float,
        llm_provider: BaseLLMProvider | None = None,
        model: str | None = None,
    ) -> ConflictAnalysisOutput:
        if existing.content.strip().lower() == candidate.content.strip().lower() or similarity >= 0.94:
            return ConflictAnalysisOutput(
                relationship="duplicate",
                reason=f"Near-exact duplicate (similarity={similarity:.2f})",
                confidence=0.95,
            )

        provider = llm_provider or self.llm_provider
        if provider.is_configured:
            prompt = (
                f"Existing memory (category={existing.category}): {sanitize_untrusted_memory_text(existing.content)}\n"
                f"New candidate (category={candidate.category}): {sanitize_untrusted_memory_text(candidate.content)}\n"
                f"Cosine similarity: {similarity:.3f}"
            )
            try:
                res = provider.complete(
                    messages=[
                        LLMMessage(role="system", content=CONFLICT_SYSTEM_PROMPT),
                        LLMMessage(role="user", content=prompt),
                    ],
                    model=model,
                    temperature=0.1,
                    max_tokens=300,
                    json_mode=True,
                )
                parsed = _parse_conflict_json(res.content)
                if parsed is not None:
                    return parsed
            except ExternalServiceError as exc:
                logger.warning("Conflict LLM analysis failed, falling back to heuristics: %s", exc.detail)

        return _heuristic_conflict_check(existing, candidate, similarity)

    def ingest_extracted_memory(
        self,
        db: Session,
        user_id: str,
        candidate: ExtractedMemoryItem,
        conversation_id: str | None = None,
        message_id: str | None = None,
        source_excerpt: str | None = None,
        source_timestamp=None,
        llm_provider: BaseLLMProvider | None = None,
        model: str | None = None,
    ) -> tuple[Memory | None, str]:
        """Store or update memory with version history and conflict detection.
        Returns (memory_or_none, outcome) where outcome is one of:
        'created' | 'updated' | 'pending_confirmation' | 'duplicate_skipped'."""
        settings = get_settings()
        repo = MemoryRepository(db)

        candidate_vec = self.embedding_service.embed_text(candidate.content)
        hits = self.vector_store.query_user_memories(
            user_id=user_id,
            query_embedding=candidate_vec,
            n_results=5,
        )

        # Find highest-similarity active memory overall and in the same category
        best_any: Memory | None = None
        best_any_sim = 0.0
        best_same_cat: Memory | None = None
        best_same_cat_sim = 0.0
        if hits:
            hit_ids = [h["memory_id"] for h in hits]
            active_map = {
                m.id: m for m in repo.get_many_by_ids_for_user(hit_ids, user_id, include_superseded=False)
            }
            for hit in hits:
                mem = active_map.get(hit["memory_id"])
                if not mem:
                    continue
                sim = float(hit["similarity"])
                if sim > best_any_sim:
                    best_any = mem
                    best_any_sim = sim
                if mem.category == candidate.category and sim > best_same_cat_sim:
                    best_same_cat = mem
                    best_same_cat_sim = sim

        top_existing: Memory | None = None
        top_similarity = 0.0
        if best_any is not None and best_any_sim >= settings.conflict_similarity_threshold:
            top_existing = best_any
            top_similarity = best_any_sim
        elif best_same_cat is not None and best_same_cat_sim >= 0.25:
            top_existing = best_same_cat
            top_similarity = best_same_cat_sim

        if top_existing is not None:
            analysis = self._analyze_relationship(
                top_existing, candidate, top_similarity, llm_provider=llm_provider, model=model
            )

            if analysis.relationship == "duplicate":
                return None, "duplicate_skipped"

            if analysis.relationship == "update" and analysis.confidence >= 0.75:
                new_content = (analysis.merged_content or candidate.content).strip()
                next_ver = top_existing.current_version + 1
                top_existing.category = candidate.category
                top_existing.content = new_content
                top_existing.importance = max(top_existing.importance, candidate.importance)
                top_existing.confidence = candidate.confidence
                top_existing.current_version = next_ver
                top_existing.conflict_reason = analysis.reason
                top_existing.embedding_status = "pending"
                db.add(top_existing)
                db.flush()

                ver = repo.add_version(
                    memory_id=top_existing.id,
                    branch_id=top_existing.active_branch_id,
                    version_number=next_ver,
                    category=top_existing.category,
                    content=new_content,
                    importance=top_existing.importance,
                    confidence=top_existing.confidence,
                    change_reason=analysis.reason,
                    change_type="conflict_resolved",
                    created_by_user_id=user_id,
                )
                self.provenance_service.record_source(
                    db=db,
                    memory_id=top_existing.id,
                    version_id=ver.id,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    message_id=message_id,
                    source_excerpt=source_excerpt,
                    source_timestamp=source_timestamp,
                )
                self.sync_reconciler.sync_memory_now(db, top_existing)
                return top_existing, "updated"

            if analysis.relationship in ("contradiction", "uncertain", "update"):
                pending_mem = repo.create_memory(
                    user_id=user_id,
                    category=candidate.category,
                    content=candidate.content,
                    importance=candidate.importance,
                    confidence=candidate.confidence,
                    status="pending_confirmation",
                    supersedes_memory_id=top_existing.id,
                    conflict_reason=analysis.reason,
                )
                ver = repo.add_version(
                    memory_id=pending_mem.id,
                    branch_id=pending_mem.active_branch_id,
                    version_number=1,
                    category=pending_mem.category,
                    content=pending_mem.content,
                    importance=pending_mem.importance,
                    confidence=pending_mem.confidence,
                    change_reason=f"Pending confirmation against memory {top_existing.id}: {analysis.reason}",
                    change_type="created",
                    created_by_user_id=user_id,
                )
                self.provenance_service.record_source(
                    db=db,
                    memory_id=pending_mem.id,
                    version_id=ver.id,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    message_id=message_id,
                    source_excerpt=source_excerpt,
                    source_timestamp=source_timestamp,
                )
                return pending_mem, "pending_confirmation"

        # Default: brand new active memory
        new_mem = repo.create_memory(
            user_id=user_id,
            category=candidate.category,
            content=candidate.content,
            importance=candidate.importance,
            confidence=candidate.confidence,
            status="active",
        )
        ver = repo.add_version(
            memory_id=new_mem.id,
            branch_id=new_mem.active_branch_id,
            version_number=1,
            category=new_mem.category,
            content=new_mem.content,
            importance=new_mem.importance,
            confidence=new_mem.confidence,
            change_reason="Extracted from conversation",
            change_type="created",
            created_by_user_id=user_id,
        )
        self.provenance_service.record_source(
            db=db,
            memory_id=new_mem.id,
            version_id=ver.id,
            user_id=user_id,
            conversation_id=conversation_id,
            message_id=message_id,
            source_excerpt=source_excerpt,
            source_timestamp=source_timestamp,
        )
        self.sync_reconciler.sync_memory_now(db, new_mem)
        return new_mem, "created"
