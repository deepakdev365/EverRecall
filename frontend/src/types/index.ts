export interface ProviderInfo {
  id: string;
  display_name: string;
  configured: boolean;
  default_model: string;
  models: string[];
  unavailable_reason: string | null;
}

export interface ProvidersListResponse {
  default_provider: string;
  providers: ProviderInfo[];
}

export interface Conversation {
  id: string;
  user_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface Message {
  id: string;
  conversation_id: string;
  user_id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  token_count: number;
  created_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

export type MemoryStatus = 'active' | 'superseded' | 'pending_confirmation' | 'deleted';

export interface Memory {
  id: string;
  user_id: string;
  category: string;
  content: string;
  importance: number;
  confidence: number;
  status: MemoryStatus;
  current_version: number;
  supersedes_memory_id: string | null;
  conflict_reason: string | null;
  vector_id: string | null;
  embedding_model: string | null;
  embedding_status: string;
  sync_error: string | null;
  last_synced_at: string | null;
  source_conversation_id: string | null;
  source_conversation_title: string | null;
  source_message_id: string | null;
  source_excerpt: string | null;
  created_at: string;
  updated_at: string;
}

export interface MemoryVersion {
  id: string;
  memory_id: string;
  branch_id: string | null;
  version_number: number;
  category: string;
  content: string;
  importance: number;
  confidence: number;
  change_reason: string;
  change_type: string;
  created_by_user_id: string;
  created_at: string;
}

export interface MemoryVersionDiff {
  memory_id: string;
  from_version: MemoryVersion;
  to_version: MemoryVersion;
  content_changed: boolean;
  category_changed: boolean;
  importance_delta: number;
  unified_diff: string[];
}

export interface MemorySource {
  id: string;
  memory_id: string;
  version_id: string | null;
  conversation_id: string | null;
  conversation_title: string | null;
  message_id: string | null;
  source_excerpt: string | null;
  source_timestamp: string | null;
  extraction_timestamp: string;
}

export interface RetrievedMemoryEvidence {
  memory_id: string;
  version_number: number;
  category: string;
  content: string;
  status: string;
  importance: number;
  confidence: number;
  vector_similarity: number;
  keyword_overlap: number;
  composite_score: number;
  accepted: boolean;
  filter_reason: string;
  memory_origin?: 'active_memory' | 'historical_version' | 'superseded_memory';
  is_historical?: boolean;
  recorded_at?: string | null;
  included_in_prompt?: boolean;
  source_conversation_id: string | null;
  source_conversation_title: string | null;
  source_message_id: string | null;
  source_excerpt: string | null;
}

export interface RetrievalLogItem {
  id: string;
  user_id: string;
  conversation_id: string | null;
  query: string;
  top_k: number;
  similarity_threshold: number;
  retrieved_count: number;
  retrieved_memories_json: RetrievedMemoryEvidence[];
  reconstructed_context: string | null;
  baseline_input_tokens: number;
  everrecall_input_tokens: number;
  context_tokens: number;
  response_tokens: number;
  token_reduction_pct: number;
  retrieval_latency_ms: number;
  total_latency_ms: number;
  llm_model: string | null;
  created_at: string;
}

export interface TokenComparisonMetrics {
  baseline_input_tokens: number;
  everrecall_input_tokens: number;
  context_tokens: number;
  response_tokens: number;
  total_tokens: number;
  usage_source: string;
  estimated_cost_usd: number | null;
  token_reduction_pct: number;
  retrieval_latency_ms: number;
  total_latency_ms: number;
  baseline_message_count: number;
  retrieved_memory_count: number;
  methodology_note: string;
}

export interface ChatResponse {
  conversation_id: string;
  user_message_id: string;
  assistant_message_id: string;
  assistant_response: string;
  mode: 'with_everrecall' | 'baseline';
  llm_provider: string;
  llm_model: string;
  retrieval_log_id: string | null;
  retrieved_memory_count: number;
  memories_included_count: number;
  sent_memory_ids: string[];
  memories_sent_to_llm: boolean;
  answer_source: 'persistent_memories' | 'conversation_history' | 'no_memory_context';
  current_conversation_history_included: boolean;
  retrieved_memories: RetrievedMemoryEvidence[];
  reconstructed_context: string;
  extracted_memories: Memory[];
  pending_conflicts: Memory[];
  extraction_error: string | null;
  token_comparison: TokenComparisonMetrics | null;
}

export interface BackfillResponse {
  conversations_scanned: number;
  messages_scanned: number;
  memories_created: number;
  memories_updated: number;
  pending_conflicts: number;
  errors: string[];
}

export interface SyncReconcileResponse {
  checked_count: number;
  reindexed_count: number;
  deleted_vectors_cleaned: number;
  failed_count: number;
  details: string[];
}

export interface ComparisonRun {
  id: string;
  scenario_name: string;
  scenario_type: string;
  question: string;
  provider: string;
  model: string;
  conversation_id: string | null;
  baseline_input_tokens: number;
  baseline_output_tokens: number;
  baseline_total_tokens: number;
  baseline_usage_source: string;
  baseline_latency_ms: number;
  baseline_cost_usd: number | null;
  baseline_message_count: number;
  baseline_response: string;
  everrecall_input_tokens: number;
  everrecall_output_tokens: number;
  everrecall_total_tokens: number;
  everrecall_usage_source: string;
  everrecall_retrieval_latency_ms: number;
  everrecall_latency_ms: number;
  everrecall_cost_usd: number | null;
  retrieved_memory_count: number;
  reconstructed_context: string | null;
  everrecall_response: string;
  input_token_reduction_pct: number;
  total_token_reduction_pct: number;
  retrieval_success: boolean;
  created_at: string;
}

export interface HistoricalMessageInput {
  role: 'user' | 'assistant';
  content: string;
}

export interface ReproduciblePreset {
  id: string;
  name: string;
  scenario_type: 'same_conversation' | 'cross_conversation';
  description: string;
  question: string;
  seed_memories: { category: string; content: string; importance: number }[];
  context_messages: HistoricalMessageInput[];
}
