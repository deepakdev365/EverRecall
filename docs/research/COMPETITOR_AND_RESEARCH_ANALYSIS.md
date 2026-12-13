# Competitor & Academic Research Analysis

> **Evidence Hygiene Note**: This analysis strictly separates capabilities verified in public documentation/papers from unverified capabilities and explicitly scopes EverRecall's tested MVP contributions.

## 1. Existing Systems & Benchmarks Reviewed

### Mem0
- **Verified in Documentation/Paper**:
  - Hybrid storage combining key-value metadata, vector search, and optional graph memory (entities and relationships).
  - Automatic extraction of concise facts from dialogue, multi-level scoping (user/agent/session/run), and conflict resolution that updates/invalidates outdated facts so newer facts supersede older ones.
  - Managed/enterprise offerings include history tracking and audit trails.
- **Not Verified in Our Local Experiments**:
  - We did not run Mem0 locally in this MVP benchmark; all Mem0 capabilities above are cited from official Mem0 documentation and arXiv publications.

### Zep & Graphiti
- **Verified in Documentation**:
  - Graphiti (Apache-2.0, by Zep) builds temporal knowledge graphs ("Context Graphs") over Neo4j/FalkorDB.
  - Uses a **bi-temporal data model** (valid time + recorded/transaction time) and closes validity windows on contradicted edges rather than deleting them, preserving point-in-time historical context.
  - Episodic ingestion links extracted edges back to source episodes; hybrid retrieval combines vector similarity, full-text keyword search, and graph traversal; supports an MCP server.
- **Not Verified in Our Local Experiments**:
  - Graphiti's Neo4j query latency and accuracy on LongMemEval were not reproduced locally in this session.

### Letta (formerly MemGPT)
- **Verified in Documentation**:
  - Models the LLM as an operating system managing tiered memory: always-in-context **Core Memory Blocks** (XML-framed editable blocks with char limits), **Archival Memory** (vector/DB searched via agent tool calls), and **Recall Memory** (message history).
  - Supports self-editing memory tools (`core_memory_append`, `core_memory_replace`), multi-agent shared blocks, and MemFS git-backed markdown memory in Letta Code.
- **Not Verified in Our Local Experiments**:
  - Letta agent multi-step tool loop overhead was not benchmarked locally.

### LongMemEval (arXiv:2410.10813) & LoCoMo (arXiv:2402.17753)
- **Verified in Papers**:
  - **LoCoMo** (Maharana et al., ACL) evaluates multi-session dialogues (up to 35 sessions, ~300-600 turns) across single-hop, multi-hop, temporal reasoning, and summarization tasks, showing standard RAG/long-context setups lag human accuracy on temporal/causal dynamics.
  - **LongMemEval** (Wu et al.) evaluates five chat-assistant memory competencies: information extraction, multi-session reasoning, temporal reasoning, knowledge updates, and abstention, demonstrating significant accuracy degradation (~30%+) when assistants track evolving user knowledge over extended histories.

## 2. Comparative Feature Matrix

| Dimension | Mem0 (Docs) | Zep / Graphiti (Docs) | Letta / MemGPT (Docs) | EverRecall MVP (Verified in Code) |
|-----------|-------------|-----------------------|-----------------------|-----------------------------------|
| Primary Storage | Vector + KV + optional Graph | Temporal Graph (Neo4j/FalkorDB) | Tiered DB + Core Blocks | MySQL 8 (truth) + ChromaDB (vector index) |
| Conflict Handling | Supersession / updates | Bi-temporal edge invalidation | Agent self-edits core blocks | Similarity + LLM/heuristic classifier + user confirmation queue |
| Immutable Version History & Restore | History tracking (enterprise) | Temporal edge validity windows | Git-backed MemFS (Letta Code) | Linear immutable `memory_versions` + diff + non-destructive restore |
| Retrieval Explainability UI | Limited/SDK-focused | Graph edge inspection | Tool call trace | Dedicated Inspector UI: accepted vs filtered candidates + deterministic filter reasons |
| Source Provenance UI | Episode/session metadata | Episode-to-edge links | Recall history | `memory_sources` linking memory+version -> conversation+message excerpt |
| Dual-Store Consistency & Reconcile | Managed internally | Managed in graph engine | Managed in Letta server | Explicit `embedding_status` state machine + `/reconcile-sync` endpoint |

## 3. Genuine Engineering Contributions & Research Opportunities
1. **Transparent Retrieval Evidence Separation**: EverRecall separates deterministic vector/lexical scoring (`vector_similarity`, `keyword_overlap`, `composite_score`, `filter_reason`) from LLM-generated responses in both API logs and UI, avoiding post-hoc LLM rationalization.
2. **Human-in-the-Loop Conflict Confirmation**: Rather than silently overwriting uncertain contradictions, EverRecall quarantines ambiguous updates as `pending_confirmation` with `confirm_update`, `keep_both`, and `reject_new` actions.
3. **Next Research Opportunities (P2 / Post-MVP)**: Running LongMemEval and LoCoMo standardized test harnesses against EverRecall + Groq to measure quantitative QA F1, knowledge-update accuracy, and abstention precision compared to Mem0 and Graphiti.
