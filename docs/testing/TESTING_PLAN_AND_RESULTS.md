# EverRecall Testing Plan & Verified Results

## 1. Test Environment
- **Relational Database**: Real MySQL 8.0.46 (`everrecall_test`) running locally on `127.0.0.1:3306`
- **Vector Store**: Real ChromaDB `PersistentClient` (isolated temp directory per test session)
- **Embedding Model**: Real local `SentenceTransformer("all-MiniLM-L6-v2")` (384-dim normalized vectors)
- **LLM Provider**: `MockLLMProvider` implementing `BaseLLMProvider` via FastAPI dependency overrides for deterministic CI/local test execution without paid API calls

## 2. Backend Automated Test Suite (`pytest -v`)
Executed 12 test functions across 5 test modules covering all 18 required test scenarios:
- `tests/test_auth_and_isolation.py`:
  - `test_user_registration_login_and_me` — Registration, duplicate email 409, login, wrong-password 403, protected `/me`, unauthenticated 401.
  - `test_strict_user_data_isolation` — Cross-user 404/isolation on conversations, memories, edits, deletions, and ChromaDB vector search.
- `tests/test_conversations_and_messages.py`:
  - `test_conversation_and_message_lifecycle` — Creation, message persistence with token counts, listing, deletion.
- `tests/test_memory_extraction_and_validation.py`:
  - `test_structured_extraction_and_validation` — Trivial greeting skip + Pydantic structured JSON extraction.
  - `test_malformed_json_invalid_categories_and_llm_failure` — Malformed JSON resilience, category normalization (`other`), low-importance filtering, LLM outage graceful handling.
  - `test_prompt_injection_sanitization` — Neutralization of `<system>` tags, backtick fences, and instruction-override phrases.
- `tests/test_retrieval_versioning_provenance.py`:
  - `test_embedding_generation_and_semantic_retrieval` — 384-d embeddings, semantic recall without exact keywords, irrelevant-query threshold filtering.
  - `test_versioning_comparison_restore_provenance_and_deletion` — v1 -> v2 edit, `unified_diff` compare, non-destructive restore creating v3, `memory_sources` provenance, and deletion preventing stale vector recall.
- `tests/test_chat_conflict_sync_and_tokens.py`:
  - `test_chat_context_extraction_conflict_and_token_comparison` — Multi-turn chat + `"learning Java"` -> `"switched to Python"` conflict update to v2 + Approach A vs B token reduction + retrieval logs + dashboard analytics.
  - `test_uncertain_conflict_requires_user_confirmation` — Contradiction quarantine (`pending_confirmation`) + `confirm_update` resolution.
  - `test_vector_sync_failure_and_reconciliation` — MySQL durability during simulated ChromaDB write outage + `/api/memories/reconcile-sync` recovery.
  - `test_groq_api_failure_returns_503` — Clean HTTP 503 surface on Groq outage.

**Result**: 12 passed, 0 failed (`ruff check app tests`: 0 errors).

## 3. Frontend Verification
- `npx tsc --noEmit` / `tsc -b`: 0 TypeScript errors.
- `npm run lint` (`eslint .`): 0 errors (1 fast-refresh warning in `AuthContext.tsx`).
- `npm run build` (`vite build`): Succeeded (`dist/` built cleanly).
