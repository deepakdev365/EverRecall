# EverRecall Database Schema (SQLite Primary POC / MySQL 8 Compatible)

## Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ conversations : owns
    users ||--o{ memories : owns
    users ||--o{ retrieval_logs : generates
    conversations ||--o{ messages : contains
    memories ||--o{ memory_branches : has
    memories ||--o{ memory_versions : tracks
    memories ||--o{ memory_sources : traced_by
    conversations ||--o{ memory_sources : originates
    messages ||--o{ memory_sources : extracted_from
    memory_versions ||--o{ memory_sources : linked_to
```

## Tables & Indexing Strategy

1. `users`: `id (PK, CHAR/VARCHAR 36)`, `email (UNIQUE)`, `full_name`, `hashed_password`, `is_active`, `retrieval_top_k`, `similarity_threshold`, `max_context_tokens`, `auto_extract_memories`, timestamps.
2. `conversations`: `id (PK)`, `user_id (FK -> users.id CASCADE)`, `title`, timestamps; composite index `(user_id, updated_at)`.
3. `messages`: `id (PK)`, `conversation_id (FK -> conversations.id CASCADE)`, `user_id (FK)`, `role`, `content`, `token_count`, `created_at`; composite index `(conversation_id, created_at)`.
4. `memories`: `id (PK)`, `user_id (FK)`, `category`, `content`, `importance`, `confidence`, `status`, `current_version`, `active_branch_id`, `supersedes_memory_id (self-FK SET NULL)`, `conflict_reason`, `vector_id`, `embedding_model`, `embedding_status`, `sync_error`, `last_synced_at`, timestamps.
5. `memory_branches`: `id (PK)`, `memory_id (FK CASCADE)`, `branch_name`, `parent_version_id`, `is_default`, `status`, `created_at`; unique `(memory_id, branch_name)`.
6. `memory_versions`: `id (PK)`, `memory_id (FK CASCADE)`, `branch_id (FK SET NULL)`, `version_number`, `category`, `content`, `importance`, `confidence`, `change_reason`, `change_type`, `created_by_user_id (FK)`, `created_at`; unique `(memory_id, version_number)`.
7. `memory_sources`: `id (PK)`, `memory_id (FK CASCADE)`, `version_id (FK SET NULL)`, `user_id (FK CASCADE)`, `conversation_id (FK SET NULL)`, `message_id (FK SET NULL)`, `source_excerpt`, `source_timestamp`, `extraction_timestamp`.
8. `retrieval_logs`: `id (PK)`, `user_id (FK CASCADE)`, `conversation_id (FK SET NULL)`, `query`, `top_k`, `similarity_threshold`, `retrieved_count`, `retrieved_memories_json (JSON)`, `reconstructed_context`, `baseline_input_tokens`, `everrecall_input_tokens`, `context_tokens`, `response_tokens`, `token_reduction_pct`, `retrieval_latency_ms`, `total_latency_ms`, `llm_model`, `created_at`.
9. `comparison_runs`: `id (PK)`, `user_id (FK CASCADE)`, `scenario_name`, `scenario_type` (`same_conversation` | `cross_conversation`), `question`, `provider`, `model`, `conversation_id (FK SET NULL)`, baseline & everrecall token/usage/cost/latency fields, `retrieval_success`, `created_at`.

## Migrations & Storage
- **Default POC Storage**: SQLite (`backend/everrecall.db`) via SQLAlchemy 2.x; compatible with MySQL 8.0 when `DATABASE_URL` is configured.
- **Managed via Alembic**: `20261212_0001_initial_schema.py`, `20261213_0002_comparison_runs.py`, `20261214_0003_comparison_scenarios.py`.
