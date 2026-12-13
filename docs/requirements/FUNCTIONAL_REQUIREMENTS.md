# EverRecall Functional Requirements & MVP Prioritization

## 1. Problem Statement
Standard LLM chat applications rely on appending full conversation histories into the prompt window or performing stateless document RAG without memory evolution. This leads to linear token cost growth, context-window saturation, stale or contradictory facts across sessions, lack of source provenance, and opaque retrieval behavior.

## 2. Priority Matrix

| Priority | Capability | Implementation Status |
|----------|-----------|----------------------|
| P0 | User authentication (JWT + Bcrypt) & strict user data isolation | Completed |
| P0 | Conversation & message management | Completed |
| P0 | Structured LLM memory extraction with Pydantic validation | Completed |
| P0 | MySQL 8 relational storage as source of truth + Alembic | Completed |
| P0 | Local Sentence-Transformers (`all-MiniLM-L6-v2`) embedding generation | Completed |
| P0 | ChromaDB semantic retrieval with user-scoped filtering | Completed |
| P0 | Context reconstruction & memory-aware chat | Completed |
| P0 | Immutable linear memory version history | Completed |
| P0 | Source provenance tracking (`memory_sources`) | Completed |
| P0 | Professional React + TypeScript + Tailwind SaaS frontend | Completed |
| P1 | Conflict detection & explicit user confirmation workflow | Completed |
| P1 | Non-destructive version comparison & restoration | Completed |
| P1 | Retrieval explainability inspector (scores + filter reasons) | Completed |
| P1 | Approach A vs Approach B token efficiency metering | Completed |
| P1 | Dashboard & token usage analytics | Completed |
| P2 | Non-linear memory branching & merging | Schema ready (`memory_branches`); UI/merge deferred to P2 |
| P2 | Multi-agent SDK & external developer webhooks | Planned (P2) |
