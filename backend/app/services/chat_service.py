import time

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.llm.base import LLMMessage
from app.llm.registry import ProviderRegistry
from app.llm.token_counter import count_messages_tokens, count_tokens
from app.memory_engine.conflict_resolver import ConflictResolver
from app.memory_engine.context_builder import ContextBuilder
from app.memory_engine.extractor import MemoryExtractor
from app.models.entities import RetrievalLog, User
from app.repositories.conversation_repo import ConversationRepository
from app.repositories.retrieval_log_repo import RetrievalLogRepository
from app.retrieval.retrieval_service import RetrievalService
from app.schemas.memory import MemoryResponse
from app.schemas.retrieval import ChatRequest, ChatResponse, TokenComparisonMetrics
from app.services.memory_service import MemoryService

logger = get_logger(__name__)


class ChatService:
    """Orchestrates memory-enabled or baseline chat across Groq, Gemini, and OpenAI."""

    def __init__(
        self,
        provider_registry: ProviderRegistry,
        retrieval_service: RetrievalService,
        context_builder: ContextBuilder,
        extractor: MemoryExtractor,
        conflict_resolver: ConflictResolver,
        memory_service: MemoryService,
    ) -> None:
        self.provider_registry = provider_registry
        self.retrieval_service = retrieval_service
        self.context_builder = context_builder
        self.extractor = extractor
        self.conflict_resolver = conflict_resolver
        self.memory_service = memory_service

    def handle_chat(self, db: Session, user: User, req: ChatRequest) -> ChatResponse:
        total_start = time.perf_counter()
        settings = get_settings()
        conv_repo = ConversationRepository(db)
        log_repo = RetrievalLogRepository(db)

        provider, target_model = self.provider_registry.resolve(req.provider, req.model)

        # 1. Resolve or create conversation
        if req.conversation_id:
            conv = conv_repo.get_by_id_for_user(req.conversation_id, user.id)
            if not conv:
                raise NotFoundError("Conversation")
        else:
            title = req.message.strip()[:60] or "New Conversation"
            conv = conv_repo.create(user_id=user.id, title=title)

        prior_messages = conv_repo.list_messages(conv.id, user.id)
        prior_dicts = [
            {"role": m.role, "content": m.content}
            for m in prior_messages
            if m.role in ("user", "assistant")
        ]

        # 2. Persist user message
        user_msg = conv_repo.add_message(
            conversation_id=conv.id,
            user_id=user.id,
            role="user",
            content=req.message,
            token_count=count_tokens(req.message),
        )
        if conv.title == "New Conversation":
            conv.title = req.message.strip()[:60] or "New Conversation"
            db.add(conv)
        db.flush()

        top_k = req.top_k or user.retrieval_top_k
        threshold = (
            req.similarity_threshold
            if req.similarity_threshold is not None
            else user.similarity_threshold
        )

        baseline_payload = self.context_builder.build_baseline_messages_for_token_comparison(
            historical_messages=prior_dicts,
            current_query=req.message,
        )
        estimated_baseline_tokens = count_messages_tokens(baseline_payload)

        if req.mode == "baseline":
            baseline_llm_msgs = [
                LLMMessage(role=m["role"], content=m["content"]) for m in baseline_payload
            ]
            llm_result = provider.complete(
                messages=baseline_llm_msgs,
                model=target_model,
                temperature=settings.llm_temperature,
                max_tokens=settings.llm_max_tokens,
            )
            assistant_msg = conv_repo.add_message(
                conversation_id=conv.id,
                user_id=user.id,
                role="assistant",
                content=llm_result.content,
                token_count=llm_result.completion_tokens,
            )
            total_latency_ms = round((time.perf_counter() - total_start) * 1000, 2)
            db.commit()

            token_comparison = (
                TokenComparisonMetrics(
                    baseline_input_tokens=llm_result.prompt_tokens,
                    everrecall_input_tokens=llm_result.prompt_tokens,
                    context_tokens=0,
                    response_tokens=llm_result.completion_tokens,
                    total_tokens=llm_result.total_tokens,
                    usage_source=llm_result.usage_source,
                    estimated_cost_usd=llm_result.estimated_cost_usd,
                    token_reduction_pct=0.0,
                    retrieval_latency_ms=0.0,
                    total_latency_ms=total_latency_ms,
                    baseline_message_count=len(prior_dicts) + 1,
                    retrieved_memory_count=0,
                    methodology_note=(
                        "Baseline mode ran without EverRecall memory retrieval: the full conversation "
                        "history was sent directly to the selected LLM."
                    ),
                )
                if req.compare_baseline
                else None
            )

            return ChatResponse(
                conversation_id=conv.id,
                user_message_id=user_msg.id,
                assistant_message_id=assistant_msg.id,
                assistant_response=llm_result.content,
                mode="baseline",
                llm_provider=provider.provider_name,
                llm_model=llm_result.model,
                retrieval_log_id=None,
                retrieved_memory_count=0,
                memories_included_count=0,
                sent_memory_ids=[],
                memories_sent_to_llm=False,
                answer_source="conversation_history",
                current_conversation_history_included=True,
                retrieved_memories=[],
                reconstructed_context="",
                extracted_memories=[],
                extraction_error=None,
                pending_conflicts=[],
                token_comparison=token_comparison,
            )

        # Mode B: With EverRecall (semantic retrieval + compact reconstructed context)
        search_res = self.retrieval_service.search_memories(
            db=db,
            user_id=user.id,
            query=req.message,
            top_k=top_k,
            similarity_threshold=threshold,
        )
        llm_messages, context_block, context_tokens, included_keys = (
            self.context_builder.build_everrecall_messages_with_telemetry(
                user_query=req.message,
                memories=search_res.results,
                max_context_tokens=user.max_context_tokens,
            )
        )
        included_key_set = set(included_keys)
        sent_memory_ids: list[str] = []
        for ev in search_res.results:
            if (ev.memory_id, ev.version_number) in included_key_set:
                ev.included_in_prompt = True
                if ev.memory_id not in sent_memory_ids:
                    sent_memory_ids.append(ev.memory_id)
        memories_sent = len(included_keys) > 0
        answer_source = "persistent_memories" if memories_sent else "no_memory_context"

        logger.info(
            "Prepared LLM request with EverRecall context",
            extra={
                "extra_data": {
                    "provider": provider.provider_name,
                    "model": target_model,
                    "memories_sent_to_llm": memories_sent,
                    "memories_included_count": len(included_keys),
                    "retrieved_ids": [m.memory_id for m in search_res.results],
                    "sent_memory_ids": sent_memory_ids,
                    "similarities": [m.vector_similarity for m in search_res.results],
                    "context_tokens": context_tokens,
                }
            },
        )

        llm_result = provider.complete(
            messages=llm_messages,
            model=target_model,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
        )

        everrecall_input_tokens = llm_result.prompt_tokens
        response_tokens = llm_result.completion_tokens

        reduction_pct = (
            round(
                ((estimated_baseline_tokens - everrecall_input_tokens) / estimated_baseline_tokens)
                * 100.0,
                2,
            )
            if estimated_baseline_tokens > 0
            else 0.0
        )

        assistant_msg = conv_repo.add_message(
            conversation_id=conv.id,
            user_id=user.id,
            role="assistant",
            content=llm_result.content,
            token_count=response_tokens,
        )

        should_extract = (
            req.extract_memories if req.extract_memories is not None else user.auto_extract_memories
        )
        extracted_models = []
        pending_models = []
        extraction_error: str | None = None

        if should_extract:
            candidates, extraction_error = self.extractor.extract_with_status(
                req.message,
                llm_provider=provider,
                model=target_model,
            )
            for candidate in candidates:
                mem, outcome = self.conflict_resolver.ingest_extracted_memory(
                    db=db,
                    user_id=user.id,
                    candidate=candidate,
                    conversation_id=conv.id,
                    message_id=user_msg.id,
                    source_excerpt=req.message,
                    source_timestamp=user_msg.created_at,
                    llm_provider=provider,
                    model=target_model,
                )
                if mem is not None:
                    if outcome == "pending_confirmation":
                        pending_models.append(mem)
                    else:
                        extracted_models.append(mem)

        total_latency_ms = round((time.perf_counter() - total_start) * 1000, 2)

        all_candidates_json = [
            ev.model_dump(mode="json") for ev in (search_res.results + search_res.rejected_candidates)
        ]
        log = RetrievalLog(
            user_id=user.id,
            conversation_id=conv.id,
            query=req.message,
            top_k=top_k,
            similarity_threshold=threshold,
            retrieved_count=len(search_res.results),
            retrieved_memories_json=all_candidates_json,
            reconstructed_context=context_block,
            baseline_input_tokens=estimated_baseline_tokens,
            everrecall_input_tokens=everrecall_input_tokens,
            context_tokens=context_tokens,
            response_tokens=response_tokens,
            token_reduction_pct=reduction_pct,
            retrieval_latency_ms=search_res.retrieval_latency_ms,
            total_latency_ms=total_latency_ms,
            llm_model=f"{provider.provider_name}:{llm_result.model}",
        )
        log_repo.create(log)
        db.commit()
        db.refresh(log)

        extracted_responses: list[MemoryResponse] = self.memory_service.to_responses(
            db, user.id, extracted_models
        )
        pending_conflicts: list[MemoryResponse] = self.memory_service.to_responses(
            db, user.id, pending_models
        )

        token_comparison = (
            TokenComparisonMetrics(
                baseline_input_tokens=estimated_baseline_tokens,
                everrecall_input_tokens=everrecall_input_tokens,
                context_tokens=context_tokens,
                response_tokens=response_tokens,
                total_tokens=llm_result.total_tokens,
                usage_source=llm_result.usage_source,
                estimated_cost_usd=llm_result.estimated_cost_usd,
                token_reduction_pct=reduction_pct,
                retrieval_latency_ms=search_res.retrieval_latency_ms,
                total_latency_ms=total_latency_ms,
                baseline_message_count=len(prior_dicts) + 1,
                retrieved_memory_count=len(search_res.results),
                methodology_note=(
                    f"EverRecall prompt tokens from {llm_result.usage_source}; baseline full-history "
                    "estimate uses local tokenization of prior turns."
                ),
            )
            if req.compare_baseline
            else None
        )

        return ChatResponse(
            conversation_id=conv.id,
            user_message_id=user_msg.id,
            assistant_message_id=assistant_msg.id,
            assistant_response=llm_result.content,
            mode="with_everrecall",
            llm_provider=provider.provider_name,
            llm_model=llm_result.model,
            retrieval_log_id=log.id,
            retrieved_memory_count=len(search_res.results),
            memories_included_count=len(included_keys),
            sent_memory_ids=sent_memory_ids,
            memories_sent_to_llm=memories_sent,
            answer_source=answer_source,
            current_conversation_history_included=False,
            retrieved_memories=search_res.results,
            reconstructed_context=context_block,
            extracted_memories=extracted_responses,
            extraction_error=extraction_error,
            pending_conflicts=pending_conflicts,
            token_comparison=token_comparison,
        )
