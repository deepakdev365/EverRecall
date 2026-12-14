import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.llm.base import LLMMessage
from app.llm.registry import ProviderRegistry
from app.memory_engine.conflict_resolver import ConflictResolver
from app.memory_engine.context_builder import ContextBuilder
from app.memory_engine.extractor import MemoryExtractor
from app.models.entities import ComparisonRun, MemorySource, User
from app.provenance.provenance_service import ProvenanceService
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.memory_repo import MemoryRepository
from app.retrieval.retrieval_service import RetrievalService
from app.retrieval.sync_reconciler import SyncReconciler
from app.schemas.comparison import (
    ComparisonRunRequest,
    HistoricalMessageInput,
    ReproduciblePresetResponse,
)


REPRODUCIBLE_PRESETS: list[ReproduciblePresetResponse] = [
    ReproduciblePresetResponse(
        id="coding-profile-12",
        name="Scenario A: Student Coding Profile (12-turn same-conversation)",
        scenario_type="same_conversation",
        description=(
            "Same-conversation efficiency test: Mode A sends all 12 messages; Mode B retrieves the "
            "equivalent saved facts from that profile (CS student, switched Java->Python, EverRecall project)."
        ),
        question="Which programming language am I currently using and what project am I building?",
        seed_memories=[
            {"category": "education", "content": "The user is a Computer Science student", "importance": 0.9},
            {"category": "learning", "content": "The user switched from Java to Python", "importance": 0.9},
            {"category": "project", "content": "The user is developing EverRecall, an AI memory management project", "importance": 0.9},
        ],
        context_messages=[
            HistoricalMessageInput(role="user", content="Hi! I am a Computer Science student currently learning Java for backend work."),
            HistoricalMessageInput(role="assistant", content="Welcome! Java is a strong foundation for backend systems and object-oriented design."),
            HistoricalMessageInput(role="user", content="I am also starting a new innovation project called EverRecall, an AI memory management project."),
            HistoricalMessageInput(role="assistant", content="EverRecall sounds great. Persistent memory helps assistants retain cross-session context."),
            HistoricalMessageInput(role="user", content="Can you remind me how relational ACID transactions help with data integrity?"),
            HistoricalMessageInput(role="assistant", content="ACID transactions guarantee atomicity, consistency, isolation, and durability across multi-table updates."),
            HistoricalMessageInput(role="user", content="Also, what is the difference between L2 distance and cosine similarity for normalized vectors?"),
            HistoricalMessageInput(role="assistant", content="For unit-normalized vectors, cosine similarity aligns directly with angular direction and scales cleanly between -1 and 1."),
            HistoricalMessageInput(role="user", content="Update: I have switched from Java to Python because FastAPI and Sentence Transformers integrate smoothly."),
            HistoricalMessageInput(role="assistant", content="Noted! Moving to Python with FastAPI and Sentence Transformers is a practical fit for AI memory infrastructure."),
            HistoricalMessageInput(role="user", content="Let's also note that I prefer clean light-mode UI layouts without visual clutter."),
            HistoricalMessageInput(role="assistant", content="Understood. Clean bordered cards and clear typography keep technical workspaces readable."),
        ],
    ),
    ReproduciblePresetResponse(
        id="short-chat-2",
        name="Scenario A: Short 2-Turn Chat (Honest Overhead Case)",
        scenario_type="same_conversation",
        description=(
            "Demonstrates honestly that on very short 2-message conversations, EverRecall's compact "
            "memory framing may use slightly more tokens than sending 2 raw lines."
        ),
        question="What language am I learning?",
        seed_memories=[
            {"category": "learning", "content": "The user is learning Python", "importance": 0.85},
        ],
        context_messages=[
            HistoricalMessageInput(role="user", content="I am learning Python."),
            HistoricalMessageInput(role="assistant", content="Great, Python is very versatile."),
        ],
    ),
    ReproduciblePresetResponse(
        id="cross-conv-recall",
        name="Scenario B: Cross-Conversation Memory Capability Demo",
        scenario_type="cross_conversation",
        description=(
            "Cross-conversation memory demonstration (not pure token efficiency): Mode A starts a brand new "
            "conversation with zero prior context; Mode B retrieves persistent memories from earlier conversations."
        ),
        question="What is my name and what project am I developing?",
        seed_memories=[
            {"category": "fact", "content": "The user's name is Bob.", "importance": 0.9},
            {"category": "project", "content": "The user is developing EverRecall, an AI memory management project.", "importance": 0.9},
        ],
        context_messages=[],
    ),
]


class ComparisonService:
    """Executes Scenario A (same-conversation) and Scenario B (cross-conversation) Mode A vs B runs."""

    def __init__(
        self,
        provider_registry: ProviderRegistry,
        retrieval_service: RetrievalService,
        context_builder: ContextBuilder,
        sync_reconciler: SyncReconciler,
        provenance_service: ProvenanceService,
        extractor: MemoryExtractor,
        conflict_resolver: ConflictResolver,
    ) -> None:
        self.provider_registry = provider_registry
        self.retrieval_service = retrieval_service
        self.context_builder = context_builder
        self.sync_reconciler = sync_reconciler
        self.provenance_service = provenance_service
        self.extractor = extractor
        self.conflict_resolver = conflict_resolver

    def list_presets(self) -> list[ReproduciblePresetResponse]:
        return REPRODUCIBLE_PRESETS

    def seed_preset_memories(self, db: Session, user: User, preset_id: str) -> dict:
        preset = next((p for p in REPRODUCIBLE_PRESETS if p.id == preset_id), None)
        if preset is None:
            raise NotFoundError("Comparison preset")

        repo = MemoryRepository(db)
        existing = repo.list_all_active_for_user(user.id)
        existing_texts = {m.content.strip().lower() for m in existing}

        created_count = 0
        for item in preset.seed_memories:
            if item["content"].strip().lower() in existing_texts:
                continue
            mem = repo.create_memory(
                user_id=user.id,
                category=item["category"],
                content=item["content"],
                importance=item["importance"],
                confidence=0.9,
                status="active",
            )
            ver = repo.add_version(
                memory_id=mem.id,
                branch_id=mem.active_branch_id,
                version_number=1,
                category=mem.category,
                content=mem.content,
                importance=mem.importance,
                confidence=mem.confidence,
                change_reason=f"Seeded from reproducible preset '{preset.name}'",
                change_type="created",
                created_by_user_id=user.id,
            )
            self.provenance_service.record_source(
                db=db,
                memory_id=mem.id,
                version_id=ver.id,
                user_id=user.id,
                source_excerpt=f"Preset: {preset.name}",
            )
            self.sync_reconciler.sync_memory_now(db, mem)
            created_count += 1

        db.commit()
        return {"preset_id": preset.id, "memories_seeded": created_count}

    def run_comparison(
        self, db: Session, user: User, req: ComparisonRunRequest
    ) -> ComparisonRun:
        settings = get_settings()
        provider, target_model = self.provider_registry.resolve(req.provider, req.model)

        historical_dicts: list[dict[str, str]] = []
        conv_id: str | None = None

        if req.scenario_type == "cross_conversation":
            # Scenario B: Mode A receives ZERO prior conversation history
            historical_dicts = []
            if req.preset_id:
                self.seed_preset_memories(db, user, req.preset_id)
        else:
            # Scenario A: Same-conversation efficiency comparison (Mode A and Mode B have equivalent source info)
            if req.conversation_id:
                conv_repo = ConversationRepository(db)
                conv = conv_repo.get_by_id_for_user(req.conversation_id, user.id)
                if not conv:
                    raise NotFoundError("Conversation")
                conv_id = conv.id
                msgs = conv_repo.list_messages(conv.id, user.id)
                historical_dicts = [
                    {"role": m.role, "content": m.content}
                    for m in msgs
                    if m.role in ("user", "assistant")
                ]
                # Ensure unextracted user messages from this conversation are extracted so Mode B has equivalent info
                sourced_msg_ids = set(
                    db.scalars(
                        select(MemorySource.message_id).where(
                            MemorySource.user_id == user.id,
                            MemorySource.conversation_id == conv.id,
                            MemorySource.message_id.is_not(None),
                        )
                    ).all()
                )
                for m in msgs:
                    if m.role == "user" and m.id not in sourced_msg_ids and not self.extractor.should_skip_message(m.content):
                        candidates = self.extractor.extract(
                            m.content, llm_provider=provider, model=target_model
                        )
                        for c in candidates:
                            self.conflict_resolver.ingest_extracted_memory(
                                db=db,
                                user_id=user.id,
                                candidate=c,
                                conversation_id=conv.id,
                                message_id=m.id,
                                source_excerpt=m.content,
                                source_timestamp=m.created_at,
                                llm_provider=provider,
                                model=target_model,
                            )
                db.commit()
            elif req.context_messages:
                historical_dicts = [{"role": m.role, "content": m.content} for m in req.context_messages]
                if req.preset_id:
                    self.seed_preset_memories(db, user, req.preset_id)
            else:
                raise BadRequestError(
                    "Provide a conversation_id or context_messages for Scenario A same-conversation comparison."
                )

        # Mode A: Without EverRecall
        baseline_dicts = self.context_builder.build_baseline_messages_for_token_comparison(
            historical_messages=historical_dicts,
            current_query=req.question,
        )
        baseline_llm_messages = [LLMMessage(role=m["role"], content=m["content"]) for m in baseline_dicts]

        res_a = provider.complete(
            messages=baseline_llm_messages,
            model=target_model,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
        )

        # Mode B: With EverRecall (retrieve relevant memories + same system rules + question)
        b_start = time.perf_counter()
        top_k = req.top_k or user.retrieval_top_k
        threshold = (
            req.similarity_threshold
            if req.similarity_threshold is not None
            else user.similarity_threshold
        )
        search_res = self.retrieval_service.search_memories(
            db=db,
            user_id=user.id,
            query=req.question,
            top_k=top_k,
            similarity_threshold=threshold,
        )
        llm_messages_b, context_block, _ = self.context_builder.build_everrecall_messages(
            user_query=req.question,
            memories=search_res.results,
            max_context_tokens=user.max_context_tokens,
        )
        res_b = provider.complete(
            messages=llm_messages_b,
            model=target_model,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
        )
        everrecall_total_ms = round((time.perf_counter() - b_start) * 1000, 2)

        input_red_pct = (
            round(((res_a.prompt_tokens - res_b.prompt_tokens) / res_a.prompt_tokens) * 100.0, 2)
            if res_a.prompt_tokens > 0
            else 0.0
        )
        total_red_pct = (
            round(((res_a.total_tokens - res_b.total_tokens) / res_a.total_tokens) * 100.0, 2)
            if res_a.total_tokens > 0
            else 0.0
        )

        run = ComparisonRun(
            user_id=user.id,
            conversation_id=conv_id,
            scenario_name=req.scenario_name,
            scenario_type=req.scenario_type,
            question=req.question,
            provider=provider.provider_name,
            model=res_b.model or target_model,
            baseline_input_tokens=res_a.prompt_tokens,
            baseline_output_tokens=res_a.completion_tokens,
            baseline_total_tokens=res_a.total_tokens,
            baseline_usage_source=res_a.usage_source,
            baseline_latency_ms=res_a.latency_ms,
            baseline_cost_usd=res_a.estimated_cost_usd,
            baseline_message_count=len(historical_dicts),
            baseline_response=res_a.content,
            everrecall_input_tokens=res_b.prompt_tokens,
            everrecall_output_tokens=res_b.completion_tokens,
            everrecall_total_tokens=res_b.total_tokens,
            everrecall_usage_source=res_b.usage_source,
            everrecall_retrieval_latency_ms=search_res.retrieval_latency_ms,
            everrecall_latency_ms=everrecall_total_ms,
            everrecall_cost_usd=res_b.estimated_cost_usd,
            retrieved_memory_count=len(search_res.results),
            retrieval_success=len(search_res.results) > 0,
            reconstructed_context=context_block,
            everrecall_response=res_b.content,
            input_token_reduction_pct=input_red_pct,
            total_token_reduction_pct=total_red_pct,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return run

    def list_runs(self, db: Session, user_id: str, limit: int = 50) -> list[ComparisonRun]:
        stmt = (
            select(ComparisonRun)
            .where(ComparisonRun.user_id == user_id)
            .order_by(ComparisonRun.created_at.desc())
            .limit(limit)
        )
        return list(db.scalars(stmt).all())

    def delete_run(self, db: Session, user_id: str, run_id: str) -> None:
        run = db.scalar(
            select(ComparisonRun).where(
                ComparisonRun.id == run_id,
                ComparisonRun.user_id == user_id,
            )
        )
        if not run:
            raise NotFoundError("Comparison run")
        db.delete(run)
        db.commit()
