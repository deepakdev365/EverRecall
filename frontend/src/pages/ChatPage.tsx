import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  BookmarkCheck,
  Bot,
  Check,
  ChevronRight,
  Cpu,
  Info,
  Loader2,
  MessageSquare,
  MessageSquarePlus,
  PanelRightClose,
  PanelRightOpen,
  Send,
  Sparkles,
  Trash2,
  User as UserIcon,
  X,
} from 'lucide-react';
import { CategoryBadge, StatusBadge } from '../components/StatusBadge';
import { Button } from '../components/ui/Button';
import { ConfirmDialog } from '../components/ui/Modal';
import { ToastBanner } from '../components/ui/ToastBanner';
import { Tooltip } from '../components/ui/Tooltip';
import {
  chatApi,
  conversationApi,
  extractApiError,
  memoryApi,
  providerApi,
  retrievalApi,
} from '../services/api';
import type {
  ChatResponse,
  Conversation,
  Memory,
  Message,
  ProviderInfo,
  RetrievedMemoryEvidence,
  TokenComparisonMetrics,
} from '../types';
import { formatFriendlyDate, formatRelevanceLabel } from '../utils/memoryLabels';

const STARTER_PROMPTS = [
  'I am a computer science student and currently learning Java.',
  'Which programming language am I learning?',
  'I have switched from Java to Python.',
];

function explainRelevance(ev: RetrievedMemoryEvidence): string {
  if (ev.keyword_overlap >= 0.4 && ev.vector_similarity >= 0.5) {
    return 'Matched both your question topic and key terms.';
  }
  if (ev.vector_similarity >= 0.55) {
    return 'Closely matched the meaning of your question.';
  }
  if (ev.keyword_overlap > 0) {
    return 'Contains related terms mentioned in your question.';
  }
  return 'Provided helpful background context for your question.';
}

export function ChatPage() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');

  // Provider & Model selection
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [selectedProvider, setSelectedProvider] = useState<string>('groq');
  const [selectedModel, setSelectedModel] = useState<string>('');
  const [chatMode, setChatMode] = useState<'with_everrecall' | 'baseline'>('with_everrecall');
  const [extractMemories, setExtractMemories] = useState(true);

  const [sending, setSending] = useState(false);
  const [loadingConv, setLoadingConv] = useState(false);
  const [error, setError] = useState('');
  const [statusMsg, setStatusMsg] = useState('');

  // Collapsible Memories & Usage Panel
  const [panelOpen, setPanelOpen] = useState(true);
  const [hasAnsweredTurn, setHasAnsweredTurn] = useState(false);
  const [lastTurnMode, setLastTurnMode] = useState<'with_everrecall' | 'baseline'>('with_everrecall');
  const [lastModelUsed, setLastModelUsed] = useState<string>('');
  const [retrieved, setRetrieved] = useState<RetrievedMemoryEvidence[]>([]);
  const [reconstructedContext, setReconstructedContext] = useState('');
  const [extracted, setExtracted] = useState<Memory[]>([]);
  const [pendingConflicts, setPendingConflicts] = useState<Memory[]>([]);
  const [memoriesSentToLlm, setMemoriesSentToLlm] = useState(false);
  const [retrievedMemoryCount, setRetrievedMemoryCount] = useState(0);
  const [memoriesIncludedCount, setMemoriesIncludedCount] = useState(0);
  const [sentMemoryIds, setSentMemoryIds] = useState<string[]>([]);
  const [answerSource, setAnswerSource] = useState<
    'persistent_memories' | 'conversation_history' | 'no_memory_context'
  >('no_memory_context');
  const [currentConvHistoryIncluded, setCurrentConvHistoryIncluded] = useState(false);
  const [extractionError, setExtractionError] = useState<string | null>(null);
  const [tokenMetrics, setTokenMetrics] = useState<TokenComparisonMetrics | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<Conversation | null>(null);
  const [deleting, setDeleting] = useState(false);

  const loadConversations = useCallback(async () => {
    try {
      const list = await conversationApi.list();
      setConversations(list);
    } catch (err) {
      setError(extractApiError(err));
    }
  }, []);

  useEffect(() => {
    loadConversations();
    providerApi
      .list()
      .then((res) => {
        setProviders(res.providers);
        const firstConfigured = res.providers.find((p) => p.configured);
        const initial =
          res.providers.find((p) => p.id === res.default_provider) ||
          firstConfigured ||
          res.providers[0];
        if (initial) {
          setSelectedProvider(initial.id);
          setSelectedModel(initial.default_model);
        }
      })
      .catch((err) => setError(extractApiError(err)));
  }, [loadConversations]);

  const currentProviderInfo = providers.find((p) => p.id === selectedProvider);

  const handleProviderChange = (providerId: string) => {
    setSelectedProvider(providerId);
    const info = providers.find((p) => p.id === providerId);
    if (info) {
      setSelectedModel(info.default_model);
    }
  };

  const selectConversation = async (id: string) => {
    setError('');
    setStatusMsg('');
    setLoadingConv(true);
    setActiveConvId(id);
    try {
      const [detail, logs] = await Promise.all([
        conversationApi.get(id),
        retrievalApi.logs({ conversation_id: id, limit: 1 }).catch(() => []),
      ]);
      setMessages(detail.messages);
      setExtracted([]);
      setPendingConflicts([]);
      setExtractionError(null);
      if (logs.length > 0) {
        const latestLog = logs[0];
        const acceptedItems = (latestLog.retrieved_memories_json || []).filter((m) => m.accepted);
        const sentItems = acceptedItems.filter((m) => m.included_in_prompt !== false);
        setHasAnsweredTurn(true);
        setLastTurnMode('with_everrecall');
        setLastModelUsed(latestLog.llm_model || '');
        setRetrieved(acceptedItems);
        setRetrievedMemoryCount(latestLog.retrieved_count);
        setMemoriesIncludedCount(sentItems.length);
        setSentMemoryIds(Array.from(new Set(sentItems.map((m) => m.memory_id))));
        setMemoriesSentToLlm(sentItems.length > 0);
        setReconstructedContext(latestLog.reconstructed_context || '');
        setAnswerSource(sentItems.length > 0 ? 'persistent_memories' : 'no_memory_context');
        setCurrentConvHistoryIncluded(false);
        setTokenMetrics(null);
      } else {
        const hasAssistant = detail.messages.some((m) => m.role === 'assistant');
        setHasAnsweredTurn(hasAssistant);
        setLastTurnMode(hasAssistant ? 'baseline' : 'with_everrecall');
        setRetrieved([]);
        setRetrievedMemoryCount(0);
        setMemoriesIncludedCount(0);
        setSentMemoryIds([]);
        setMemoriesSentToLlm(false);
        setReconstructedContext('');
        setAnswerSource(hasAssistant ? 'conversation_history' : 'no_memory_context');
        setCurrentConvHistoryIncluded(hasAssistant);
        setTokenMetrics(null);
      }
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setLoadingConv(false);
    }
  };

  const startFreshConversation = () => {
    setActiveConvId(null);
    setMessages([]);
    setHasAnsweredTurn(false);
    setRetrieved([]);
    setReconstructedContext('');
    setExtracted([]);
    setPendingConflicts([]);
    setMemoriesSentToLlm(false);
    setRetrievedMemoryCount(0);
    setMemoriesIncludedCount(0);
    setSentMemoryIds([]);
    setAnswerSource('no_memory_context');
    setCurrentConvHistoryIncluded(false);
    setExtractionError(null);
    setTokenMetrics(null);
    setError('');
    setStatusMsg('');
  };

  const confirmDeleteConversation = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await conversationApi.delete(deleteTarget.id);
      if (activeConvId === deleteTarget.id) {
        startFreshConversation();
      }
      setDeleteTarget(null);
      setStatusMsg('Conversation deleted.');
      await loadConversations();
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setDeleting(false);
    }
  };

  const handleSend = async (e: FormEvent) => {
    e.preventDefault();
    if (!input.trim() || sending) return;
    setError('');
    setStatusMsg('');
    setSending(true);
    const userText = input.trim();

    try {
      const res: ChatResponse = await chatApi.send({
        conversation_id: activeConvId ?? undefined,
        message: userText,
        provider: selectedProvider,
        model: selectedModel || undefined,
        mode: chatMode,
        extract_memories: chatMode === 'with_everrecall' ? extractMemories : false,
        compare_baseline: true,
      });
      setInput('');
      setActiveConvId(res.conversation_id);
      const detail = await conversationApi.get(res.conversation_id);
      setMessages(detail.messages);
      setHasAnsweredTurn(true);
      setLastTurnMode(res.mode);
      setLastModelUsed(`${res.llm_provider} · ${res.llm_model}`);
      setRetrieved(res.retrieved_memories);
      setReconstructedContext(res.reconstructed_context);
      setExtracted(res.extracted_memories);
      setPendingConflicts(res.pending_conflicts);
      setMemoriesSentToLlm(res.memories_sent_to_llm);
      setRetrievedMemoryCount(res.retrieved_memory_count);
      setMemoriesIncludedCount(res.memories_included_count);
      setSentMemoryIds(res.sent_memory_ids);
      setAnswerSource(res.answer_source);
      setCurrentConvHistoryIncluded(res.current_conversation_history_included);
      setExtractionError(res.extraction_error);
      setTokenMetrics(res.token_comparison);
      setPanelOpen(true);
      await loadConversations();
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setSending(false);
    }
  };

  const handleConflictAction = async (
    memoryId: string,
    action: 'confirm_update' | 'keep_both' | 'reject_new'
  ) => {
    try {
      await memoryApi.resolveConflict(memoryId, action);
      setPendingConflicts((prev) => prev.filter((m) => m.id !== memoryId));
      setStatusMsg(
        action === 'confirm_update'
          ? 'Memory updated with your confirmation.'
          : action === 'keep_both'
            ? 'Kept both memories.'
            : 'Discarded conflicting memory.'
      );
    } catch (err) {
      setError(extractApiError(err));
    }
  };

  return (
    <div className="flex h-[calc(100vh-7.5rem)] flex-col gap-4 lg:flex-row">
      {/* Left Conversation Sidebar */}
      <div className="flex w-full shrink-0 flex-col rounded-xl border border-slate-200 bg-white shadow-sm lg:w-64">
        <div className="flex items-center justify-between border-b border-slate-200 px-3.5 py-3">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Conversations
          </span>
          <Button
            variant="secondary"
            size="sm"
            onClick={startFreshConversation}
            icon={<MessageSquarePlus className="h-3.5 w-3.5" />}
          >
            New
          </Button>
        </div>
        <div className="max-h-44 flex-1 divide-y divide-slate-100 overflow-y-auto lg:max-h-none">
          {conversations.length === 0 ? (
            <div className="p-4 text-center text-xs text-slate-500">
              <MessageSquare className="mx-auto mb-2 h-5 w-5 text-slate-300" />
              No conversations yet.
            </div>
          ) : (
            conversations.map((c) => (
              <div
                key={c.id}
                className={`group flex items-center justify-between gap-2 px-3.5 py-2.5 text-sm transition-colors ${
                  activeConvId === c.id ? 'bg-slate-100 font-medium' : 'hover:bg-slate-50'
                }`}
              >
                <button
                  type="button"
                  onClick={() => selectConversation(c.id)}
                  className="min-w-0 flex-1 text-left"
                >
                  <p className="truncate text-slate-900">{c.title}</p>
                  <p className="text-xs text-slate-400">
                    {c.message_count} {c.message_count === 1 ? 'message' : 'messages'} ·{' '}
                    {formatFriendlyDate(c.updated_at)}
                  </p>
                </button>
                <button
                  type="button"
                  onClick={() => setDeleteTarget(c)}
                  aria-label={`Delete conversation ${c.title}`}
                  className="rounded-md p-1 text-slate-400 opacity-70 transition-colors hover:bg-red-50 hover:text-red-600 group-hover:opacity-100"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Center Chat Area */}
      <div className="flex min-w-0 flex-1 flex-col rounded-xl border border-slate-200 bg-white shadow-sm">
        {/* Controls Header: Provider, Model, Mode */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs">
              <Cpu className="h-3.5 w-3.5 text-blue-700" />
              <select
                aria-label="Select LLM Provider"
                value={selectedProvider}
                onChange={(e) => handleProviderChange(e.target.value)}
                className="bg-transparent font-medium text-slate-800 focus:outline-none"
              >
                {providers.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.display_name} {p.configured ? '' : '(Unavailable)'}
                  </option>
                ))}
              </select>
            </div>

            {currentProviderInfo && (
              <select
                aria-label="Select LLM Model"
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 focus:border-blue-700 focus:outline-none"
              >
                {currentProviderInfo.models.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            )}

            <div className="inline-flex rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setChatMode('with_everrecall')}
                className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                  chatMode === 'with_everrecall'
                    ? 'bg-slate-900 text-white shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                With EverRecall
              </button>
              <button
                type="button"
                onClick={() => setChatMode('baseline')}
                className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                  chatMode === 'baseline'
                    ? 'bg-slate-900 text-white shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Baseline (No Memory)
              </button>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {chatMode === 'with_everrecall' && (
              <label className="flex cursor-pointer items-center gap-1.5 text-xs font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={extractMemories}
                  onChange={(e) => setExtractMemories(e.target.checked)}
                  className="h-3.5 w-3.5 rounded border-slate-300 text-blue-700"
                />
                <span>Extract memories</span>
              </label>
            )}
            <button
              type="button"
              onClick={() => setPanelOpen((o) => !o)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              {panelOpen ? (
                <>
                  <PanelRightClose className="h-3.5 w-3.5" /> Hide Details
                </>
              ) : (
                <>
                  <PanelRightOpen className="h-3.5 w-3.5" /> Details ({retrieved.length})
                </>
              )}
            </button>
          </div>
        </div>

        {/* Provider Unconfigured Notice */}
        {currentProviderInfo && !currentProviderInfo.configured && (
          <div className="mx-4 mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
            <strong>{currentProviderInfo.display_name} is unavailable:</strong>{' '}
            {currentProviderInfo.unavailable_reason}. Add the key to your backend <code>.env</code>{' '}
            file or switch to a configured provider.
          </div>
        )}

        {(error || statusMsg) && (
          <div className="px-4 pt-3">
            {error && <ToastBanner type="error" message={error} onDismiss={() => setError('')} />}
            {statusMsg && (
              <ToastBanner type="success" message={statusMsg} onDismiss={() => setStatusMsg('')} />
            )}
          </div>
        )}

        {/* Messages */}
        <div className="flex-1 space-y-4 overflow-y-auto p-4 sm:p-5">
          {loadingConv ? (
            <div className="flex h-full items-center justify-center text-sm text-slate-500">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading conversation...
            </div>
          ) : messages.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center px-4 text-center">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-blue-200 bg-blue-50 text-blue-700">
                <Sparkles className="h-5 w-5" />
              </div>
              <h2 className="mt-4 text-base font-semibold text-slate-900">
                EverRecall Persistent Memory Chat
              </h2>
              <p className="mt-1 max-w-md text-sm text-slate-500">
                Share information in Conversation 1, then click <strong>New</strong> to test
                cross-conversation recall, or switch providers without losing saved memories.
              </p>

              <div className="mt-6 w-full max-w-lg space-y-2 text-left">
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  POC Demo Prompts
                </p>
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => setInput(prompt)}
                    className="flex w-full items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50/70 px-3.5 py-2.5 text-left text-xs text-slate-700 transition-colors hover:border-blue-300 hover:bg-white"
                  >
                    <span>{prompt}</span>
                    <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <>
              {messages.map((m) => {
                const isUser = m.role === 'user';
                return (
                  <div key={m.id} className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
                    <div
                      className={`flex max-w-[85%] gap-2.5 ${isUser ? 'flex-row-reverse' : 'flex-row'}`}
                    >
                      <div
                        className={`mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border ${
                          isUser
                            ? 'border-slate-900 bg-slate-900 text-white'
                            : 'border-blue-200 bg-blue-50 text-blue-700'
                        }`}
                      >
                        {isUser ? (
                          <UserIcon className="h-3.5 w-3.5" />
                        ) : (
                          <Bot className="h-3.5 w-3.5" />
                        )}
                      </div>
                      <div
                        className={`rounded-xl border px-4 py-3 text-sm leading-relaxed shadow-sm ${
                          isUser
                            ? 'border-slate-900 bg-slate-900 text-white'
                            : 'border-slate-200 bg-slate-50 text-slate-900'
                        }`}
                      >
                        <div className="mb-1 flex items-center justify-between gap-4 text-[11px] opacity-70">
                          <span className="font-medium">{isUser ? 'You' : 'Assistant'}</span>
                          <span>{formatFriendlyDate(m.created_at)}</span>
                        </div>
                        <div className="whitespace-pre-wrap">{m.content}</div>
                      </div>
                    </div>
                  </div>
                );
              })}

              {sending && (
                <div className="flex justify-start">
                  <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
                    <Loader2 className="h-4 w-4 animate-spin text-blue-700" />
                    <span>
                      {chatMode === 'with_everrecall'
                        ? 'Retrieving memories and querying provider...'
                        : 'Sending full history in baseline mode...'}
                    </span>
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        <form onSubmit={handleSend} className="border-t border-slate-200 bg-slate-50/50 p-3.5">
          <div className="flex gap-2">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={
                chatMode === 'with_everrecall'
                  ? 'Message EverRecall (memory-enabled)...'
                  : 'Message LLM in baseline mode (no EverRecall memory)...'
              }
              aria-label="Chat message"
              className="flex-1 rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-700/15"
            />
            <Button
              type="submit"
              loading={sending}
              disabled={!input.trim()}
              icon={<Send className="h-4 w-4" />}
            >
              {sending ? 'Sending...' : 'Send'}
            </Button>
          </div>
        </form>
      </div>

      {/* Right Panel: Memories Used & Token Usage */}
      {panelOpen && (
        <aside className="flex w-full shrink-0 flex-col gap-3 overflow-y-auto lg:w-80">
          {pendingConflicts.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 shadow-sm">
              <div className="flex items-center gap-2 text-xs font-semibold text-amber-900">
                <AlertTriangle className="h-4 w-4" />
                Memory Conflict Detected
              </div>
              <div className="mt-2.5 space-y-2.5">
                {pendingConflicts.map((c) => (
                  <div key={c.id} className="rounded-lg border border-amber-200 bg-white p-3 text-xs">
                    <p className="font-medium text-slate-900">{c.content}</p>
                    {c.conflict_reason && (
                      <p className="mt-1 text-slate-500">{c.conflict_reason}</p>
                    )}
                    <div className="mt-2.5 flex flex-wrap gap-1.5">
                      <Button
                        size="sm"
                        onClick={() => handleConflictAction(c.id, 'confirm_update')}
                        icon={<Check className="h-3 w-3" />}
                      >
                        Update
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => handleConflictAction(c.id, 'keep_both')}
                      >
                        Keep Both
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => handleConflictAction(c.id, 'reject_new')}
                        icon={<X className="h-3 w-3" />}
                      >
                        Dismiss
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Memories Used */}
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <BookmarkCheck className="h-4 w-4 text-blue-700" />
                <h2 className="text-sm font-semibold text-slate-900">
                  Memories Used ({memoriesIncludedCount})
                </h2>
              </div>
              <Tooltip text="Shows saved memories retrieved for the latest turn, whether they came from active or historical memory records, similarity score, and exact LLM prompt inclusion." />
            </div>

            {hasAnsweredTurn && lastTurnMode === 'with_everrecall' && (
              <div className="mt-2 space-y-1 text-[11px]">
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">Retrieved / Sent to LLM:</span>
                  <span className="font-mono font-medium text-slate-700">
                    {retrievedMemoryCount} retrieved · {memoriesIncludedCount} sent
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">Included in LLM prompt:</span>
                  <span
                    className={`rounded-full px-2 py-0.5 font-medium ${
                      memoriesSentToLlm
                        ? 'bg-emerald-50 text-emerald-700'
                        : 'bg-slate-100 text-slate-600'
                    }`}
                  >
                    {memoriesSentToLlm ? 'Yes (verified sent)' : 'No (0 memories sent)'}
                  </span>
                </div>
              </div>
            )}

            {!hasAnsweredTurn ? (
              <p className="mt-2.5 text-xs text-slate-500">
                Send a message to inspect retrieved memories and token usage.
              </p>
            ) : lastTurnMode === 'baseline' ? (
              <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
                Ran in <strong>Baseline Mode</strong> (without EverRecall). Full conversation
                history was sent directly and no saved memories were injected.
              </div>
            ) : retrieved.length === 0 ? (
              <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
                <div className="flex items-start gap-2">
                  <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                  <span>
                    No saved memories cleared the relevance threshold for this message, so 0 memory
                    records were sent to the AI.
                  </span>
                </div>
              </div>
            ) : (
              <div className="mt-3 space-y-2.5">
                {memoriesIncludedCount === 0 && retrieved.length > 0 && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-[11px] text-amber-800">
                    {retrieved.length} memories were retrieved, but 0 fit within the configured
                    context token budget, so none were sent to the LLM.
                  </div>
                )}
                {retrieved.map((ev) => {
                  const originLabel =
                    ev.memory_origin === 'historical_version'
                      ? `Historical v${ev.version_number}`
                      : ev.memory_origin === 'superseded_memory'
                        ? `Superseded v${ev.version_number}`
                        : `Active v${ev.version_number}`;
                  const wasSent = ev.included_in_prompt ?? true;
                  return (
                    <div
                      key={`${ev.memory_id}-v${ev.version_number}`}
                      className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <CategoryBadge category={ev.category} />
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                            ev.is_historical
                              ? 'bg-amber-100 text-amber-800'
                              : 'bg-slate-200 text-slate-700'
                          }`}
                        >
                          {originLabel}
                        </span>
                        <span className="rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700">
                          {formatRelevanceLabel(ev.vector_similarity)} ·{' '}
                          {Math.round(ev.vector_similarity * 100)}%
                        </span>
                      </div>
                      <p className="mt-2 font-medium text-slate-900">{ev.content}</p>
                      <p className="mt-1 text-[11px] text-slate-600">{explainRelevance(ev)}</p>
                      <div className="mt-1.5 flex flex-wrap items-center justify-between gap-1 text-[11px] text-slate-500">
                        <span>
                          Source:{' '}
                          <span className="font-medium">
                            {ev.source_conversation_title || 'Saved memory'}
                          </span>
                        </span>
                        <span className={wasSent ? 'text-emerald-700' : 'text-amber-700'}>
                          {wasSent ? 'Sent to LLM' : 'Truncated by budget'}
                        </span>
                      </div>
                      {ev.recorded_at && (
                        <p className="mt-0.5 text-[10px] text-slate-400">
                          Recorded {formatFriendlyDate(ev.recorded_at)}
                        </p>
                      )}
                      <Link
                        to={`/memories/${ev.memory_id}/history`}
                        className="mt-1.5 inline-block text-[11px] font-medium text-blue-700 hover:underline"
                      >
                        View history →
                      </Link>
                    </div>
                  );
                })}
              </div>
            )}

            {hasAnsweredTurn && (
              <details className="mt-3 border-t border-slate-100 pt-2.5 text-xs">
                <summary className="cursor-pointer font-medium text-slate-600 hover:text-slate-900">
                  Provenance Debug View
                </summary>
                <div className="mt-2 space-y-1.5 rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-[11px] text-slate-700">
                  <div className="flex justify-between">
                    <span className="text-slate-500">Answer source:</span>
                    <span className="font-medium">
                      {answerSource === 'persistent_memories'
                        ? 'Persistent Memories (earlier chats)'
                        : answerSource === 'conversation_history'
                          ? 'Current Conversation History (baseline)'
                          : 'No Memory Context Sent'}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-500">Current history included:</span>
                    <span className="font-mono">
                      {currentConvHistoryIncluded ? 'true' : 'false'}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-500">Retrieved / Included:</span>
                    <span className="font-mono">
                      {retrievedMemoryCount} / {memoriesIncludedCount}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500">Sent memory IDs:</span>
                    <p className="mt-0.5 break-all font-mono text-[10px] text-slate-600">
                      {sentMemoryIds.length > 0 ? sentMemoryIds.join(', ') : 'None'}
                    </p>
                  </div>
                </div>
              </details>
            )}

            {extractionError && (
              <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-[11px] text-amber-800">
                <strong>Memory extraction notice:</strong> {extractionError}
              </div>
            )}

            {reconstructedContext && (
              <details className="mt-3 border-t border-slate-100 pt-2.5 text-xs">
                <summary className="cursor-pointer font-medium text-slate-600 hover:text-slate-900">
                  View compact context sent
                </summary>
                <pre className="mt-1.5 max-h-36 overflow-y-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-2 font-mono text-[11px] text-slate-700">
                  {reconstructedContext}
                </pre>
              </details>
            )}
          </div>

          {/* Token Usage Card */}
          {tokenMetrics && (
            <div className="rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm">
              <div className="flex items-center justify-between">
                <h2 className="font-semibold text-slate-900">Token Usage</h2>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                  {tokenMetrics.usage_source}
                </span>
              </div>
              {lastModelUsed && <p className="mt-0.5 text-[11px] text-slate-500">{lastModelUsed}</p>}

              <div className="mt-3 space-y-1.5">
                <div className="flex justify-between">
                  <span className="text-slate-600">Input tokens sent</span>
                  <span className="font-mono font-medium text-slate-900">
                    {tokenMetrics.everrecall_input_tokens}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-600">Output tokens</span>
                  <span className="font-mono font-medium text-slate-900">
                    {tokenMetrics.response_tokens}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-600">Total tokens</span>
                  <span className="font-mono font-medium text-slate-900">
                    {tokenMetrics.total_tokens}
                  </span>
                </div>
                {lastTurnMode === 'with_everrecall' && (
                  <div className="flex justify-between border-t border-slate-100 pt-1.5">
                    <span className="text-slate-600">Est. baseline input</span>
                    <span className="font-mono text-slate-700">
                      {tokenMetrics.baseline_input_tokens} ({tokenMetrics.token_reduction_pct.toFixed(1)}% delta)
                    </span>
                  </div>
                )}
                {tokenMetrics.estimated_cost_usd !== null && (
                  <div className="flex justify-between text-slate-500">
                    <span>Est. cost</span>
                    <span className="font-mono">${tokenMetrics.estimated_cost_usd.toFixed(6)}</span>
                  </div>
                )}
                <div className="flex justify-between text-slate-500">
                  <span>Latency (ret / total)</span>
                  <span className="font-mono">
                    {tokenMetrics.retrieval_latency_ms}ms / {tokenMetrics.total_latency_ms}ms
                  </span>
                </div>
              </div>
            </div>
          )}

          {extracted.length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h2 className="text-sm font-semibold text-slate-900">
                Extracted Memories ({extracted.length})
              </h2>
              <div className="mt-2.5 space-y-2">
                {extracted.map((m) => (
                  <div key={m.id} className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <CategoryBadge category={m.category} />
                      <StatusBadge status={m.status} />
                    </div>
                    <p className="mt-1.5 text-slate-900">{m.content}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </aside>
      )}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        onConfirm={confirmDeleteConversation}
        title="Delete this conversation?"
        message={`Delete "${deleteTarget?.title}"? Saved memories extracted from it will remain in Memory Explorer.`}
        confirmLabel="Delete Conversation"
        loading={deleting}
      />
    </div>
  );
}
