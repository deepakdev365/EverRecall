# EverRecall System Architecture

## 1. Architectural Pattern
EverRecall is built as a **modular monolith** in FastAPI following clean Repository -> Service -> API Router separation of concerns. No business logic lives in HTTP route handlers.

```mermaid
flowchart LR
    UI["React 18 + TypeScript + Tailwind (Vite)"] -->|HTTP / REST| API["FastAPI API Gateway & Rate Limiter"]
    API --> AUTH["Local POC User Workspace (poc-user)"]
    API --> CONV["Conversation & Message Service"]
    API --> CHAT["Chat & Context Orchestrator"]
    API --> MEM["Memory, Versioning & Provenance Services"]

    CHAT --> RET["Hybrid Retrieval Service"]
    CHAT --> EXT["Memory Extractor + Conflict Resolver"]
    CHAT --> LLM["BaseLLMProvider -> Groq / Gemini / OpenAI"]

    MEM --> REPO["SQLAlchemy Repositories"]
    EXT --> REPO
    CONV --> REPO
    RET --> REPO
    RET --> CHROMA["ChromaDB Vector Index"]
    RET --> EMB["SentenceTransformer (all-MiniLM-L6-v2)"]
    REPO --> SQLITE["SQLite (Primary Source of Truth, everrecall.db)"]
```

## 2. Key Architectural Decisions (ADRs)

1. **SQLite as Primary Source of Truth; ChromaDB as Disposable Search Index**:
   - Every memory, immutable version, source link, conversation, and retrieval log is committed transactionally in SQLite (`backend/everrecall.db`; SQLAlchemy + Alembic remain compatible with MySQL 8 via `DATABASE_URL`).
   - ChromaDB stores vectors and `user_id`/`category` metadata purely for fast approximate nearest-neighbor retrieval.
   - `memories.embedding_status` (`indexed`, `pending`, `failed`, `deleted`, `synced_deleted`) ensures deleted memories never reappear via stale vectors and failed syncs can be reconciled via `/api/memories/reconcile-sync`.
2. **Provider-Independent LLM Abstraction (`BaseLLMProvider`)**:
   - `GroqLLMProvider`, `GeminiLLMProvider`, and `OpenAILLMProvider` implement `BaseLLMProvider`.
   - Tests inject `MockLLMProvider` cleanly via FastAPI dependency overrides without modifying production services.
3. **Untrusted Data Framing Against Prompt Injection**:
   - Retrieved memories and user messages are sanitized (`sanitize_untrusted_memory_text`) and wrapped in `<user_memories>` / `<user_message>` tags with explicit grounding rules.
