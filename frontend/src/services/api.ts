import axios from 'axios';
import type {
  BackfillResponse,
  ChatResponse,
  ComparisonRun,
  Conversation,
  ConversationDetail,
  HistoricalMessageInput,
  Memory,
  MemorySource,
  MemoryVersion,
  MemoryVersionDiff,
  ProvidersListResponse,
  ReproduciblePreset,
  RetrievalLogItem,
  SyncReconcileResponse,
} from '../types';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api';

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

export function extractApiError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (detail && typeof detail === 'object' && 'message' in detail) {
      return String(detail.message);
    }
    return error.message || 'Request failed';
  }
  return error instanceof Error ? error.message : 'Unexpected error';
}

export const providerApi = {
  list: () => apiClient.get<ProvidersListResponse>('/providers').then((r) => r.data),
};

export const conversationApi = {
  list: () => apiClient.get<Conversation[]>('/conversations').then((r) => r.data),
  create: (title = 'New Conversation') =>
    apiClient.post<Conversation>('/conversations', { title }).then((r) => r.data),
  get: (id: string) => apiClient.get<ConversationDetail>(`/conversations/${id}`).then((r) => r.data),
  delete: (id: string) => apiClient.delete(`/conversations/${id}`),
};

export const memoryApi = {
  list: (params?: { category?: string; status?: string; q?: string }) =>
    apiClient.get<Memory[]>('/memories', { params }).then((r) => r.data),
  create: (payload: {
    category: string;
    content: string;
    importance: number;
    confidence?: number;
    change_reason?: string;
  }) => apiClient.post<Memory>('/memories', payload).then((r) => r.data),
  update: (
    id: string,
    payload: {
      category?: string;
      content?: string;
      importance?: number;
      change_reason: string;
    }
  ) => apiClient.put<Memory>(`/memories/${id}`, payload).then((r) => r.data),
  delete: (id: string) => apiClient.delete(`/memories/${id}`),
  versions: (id: string) =>
    apiClient.get<MemoryVersion[]>(`/memories/${id}/versions`).then((r) => r.data),
  compareVersions: (id: string, fromVersion: number, toVersion: number) =>
    apiClient
      .get<MemoryVersionDiff>(`/memories/${id}/versions/compare`, {
        params: { from_version: fromVersion, to_version: toVersion },
      })
      .then((r) => r.data),
  restore: (id: string, target_version_number: number, reason: string) =>
    apiClient
      .post<Memory>(`/memories/${id}/restore`, { target_version_number, reason })
      .then((r) => r.data),
  sources: (id: string) =>
    apiClient.get<MemorySource[]>(`/memories/${id}/sources`).then((r) => r.data),
  resolveConflict: (
    id: string,
    action: 'confirm_update' | 'keep_both' | 'reject_new',
    reason?: string
  ) =>
    apiClient
      .post<Memory>(`/memories/${id}/resolve-conflict`, { action, reason })
      .then((r) => r.data),
  reconcileSync: () => apiClient.post<SyncReconcileResponse>('/memories/reconcile-sync').then((r) => r.data),
  backfill: (params?: { provider?: string; model?: string }) =>
    apiClient.post<BackfillResponse>('/memories/backfill', null, { params }).then((r) => r.data),
};

export const chatApi = {
  send: (payload: {
    conversation_id?: string;
    message: string;
    provider?: string;
    model?: string;
    mode?: 'with_everrecall' | 'baseline';
    top_k?: number;
    similarity_threshold?: number;
    extract_memories?: boolean;
    compare_baseline?: boolean;
  }) => apiClient.post<ChatResponse>('/chat', payload).then((r) => r.data),
};

export const retrievalApi = {
  logs: (params?: { conversation_id?: string; limit?: number }) =>
    apiClient.get<RetrievalLogItem[]>('/retrieval-logs', { params }).then((r) => r.data),
};

export const comparisonApi = {
  presets: () => apiClient.get<ReproduciblePreset[]>('/comparisons/presets').then((r) => r.data),
  seedPreset: (presetId: string) =>
    apiClient.post<{ preset_id: string; memories_seeded: number }>(`/comparisons/presets/${presetId}/seed`).then((r) => r.data),
  run: (payload: {
    scenario_name: string;
    scenario_type?: 'same_conversation' | 'cross_conversation';
    preset_id?: string;
    question: string;
    provider?: string;
    model?: string;
    conversation_id?: string;
    context_messages?: HistoricalMessageInput[];
  }) => apiClient.post<ComparisonRun>('/comparisons/run', payload).then((r) => r.data),
  list: () => apiClient.get<ComparisonRun[]>('/comparisons').then((r) => r.data),
  delete: (id: string) => apiClient.delete(`/comparisons/${id}`),
};
