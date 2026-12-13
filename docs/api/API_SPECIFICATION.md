# EverRecall REST API Specification

Base URL: `http://localhost:8000/api`
Interactive OpenAPI Docs: `http://localhost:8000/docs`

All endpoints except `/health`, `/api/auth/register`, and `/api/auth/login` require `Authorization: Bearer <jwt_token>`.

## Endpoints Summary

| Method | Endpoint | Purpose | Auth |
|--------|----------|---------|------|
| GET | `/health` | MySQL, ChromaDB, embedding & LLM status | Public |
| POST | `/api/auth/register` | Register user & issue JWT | Public |
| POST | `/api/auth/login` | Authenticate user & issue JWT | Public |
| GET | `/api/auth/me` | Get authenticated user profile | Bearer |
| PUT | `/api/auth/settings` | Update retrieval & extraction settings | Bearer |
| GET | `/api/auth/system-status` | Safe infrastructure & sync summary (no secrets) | Bearer |
| POST | `/api/conversations` | Create conversation | Bearer |
| GET | `/api/conversations` | List user conversations | Bearer |
| GET | `/api/conversations/{id}` | Get conversation with messages | Bearer |
| DELETE | `/api/conversations/{id}` | Delete conversation | Bearer |
| POST | `/api/conversations/{id}/messages` | Append message to conversation | Bearer |
| GET | `/api/conversations/{id}/messages` | List messages in conversation | Bearer |
| POST | `/api/memories` | Manually create memory + v1 + vector sync | Bearer |
| GET | `/api/memories` | List/filter memories (`category`, `status`, `q`) | Bearer |
| GET | `/api/memories/{id}` | Get single memory | Bearer |
| PUT | `/api/memories/{id}` | Update memory (creates immutable new version) | Bearer |
| DELETE | `/api/memories/{id}` | Soft-delete memory & purge Chroma vector | Bearer |
| POST | `/api/memories/search` | Hybrid semantic + lexical retrieval with explainability | Bearer |
| GET | `/api/memories/{id}/versions` | List immutable versions descending | Bearer |
| GET | `/api/memories/{id}/versions/compare` | Diff two versions (`from_version`, `to_version`) | Bearer |
| GET | `/api/memories/{id}/versions/{version_id}` | Get specific version record | Bearer |
| POST | `/api/memories/{id}/restore` | Restore target version as a new version | Bearer |
| GET | `/api/memories/{id}/sources` | Get provenance links to messages/conversations | Bearer |
| POST | `/api/memories/{id}/resolve-conflict` | Resolve `pending_confirmation` conflict | Bearer |
| POST | `/api/memories/reconcile-sync` | Reconcile failed/pending MySQL <-> Chroma sync | Bearer |
| POST | `/api/chat` | Memory-reconstructed AI chat + extraction + token telemetry | Bearer |
| GET | `/api/retrieval-logs` | List past retrieval logs | Bearer |
| GET | `/api/retrieval-logs/{id}` | Inspect single retrieval log | Bearer |
| GET | `/api/analytics/dashboard` | Workspace KPIs, categories, recent activity | Bearer |
| GET | `/api/analytics/token-usage` | Approach A vs B token & latency trends | Bearer |
