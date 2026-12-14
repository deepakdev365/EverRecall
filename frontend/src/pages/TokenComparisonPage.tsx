import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { BarChart3, Play, Sparkles, Trash2 } from 'lucide-react';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import { ToastBanner } from '../components/ui/ToastBanner';
import { Tooltip } from '../components/ui/Tooltip';
import { comparisonApi, conversationApi, extractApiError, providerApi } from '../services/api';
import type {
  ComparisonRun,
  Conversation,
  ProviderInfo,
  ReproduciblePreset,
} from '../types';
import { formatFriendlyDateTime } from '../utils/memoryLabels';

export function TokenComparisonPage() {
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [selectedProvider, setSelectedProvider] = useState('groq');
  const [selectedModel, setSelectedModel] = useState('');

  const [presets, setPresets] = useState<ReproduciblePreset[]>([]);
  const [selectedPresetId, setSelectedPresetId] = useState('');
  const [scenarioType, setScenarioType] = useState<'same_conversation' | 'cross_conversation'>(
    'same_conversation'
  );
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [sourceMode, setSourceMode] = useState<'preset' | 'conversation'>('preset');
  const [selectedConvId, setSelectedConvId] = useState('');

  const [scenarioName, setScenarioName] = useState('Student Coding Profile (12-turn history)');
  const [question, setQuestion] = useState(
    'Which programming language am I currently using and what project am I building?'
  );

  const [runs, setRuns] = useState<ComparisonRun[]>([]);
  const [latestRun, setLatestRun] = useState<ComparisonRun | null>(null);
  const [running, setRunning] = useState(false);
  const [seeding, setSeeding] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const loadRuns = useCallback(async () => {
    try {
      const list = await comparisonApi.list();
      setRuns(list);
      if (list.length > 0 && !latestRun) {
        setLatestRun(list[0]);
      }
    } catch (err) {
      setError(extractApiError(err));
    }
  }, [latestRun]);

  useEffect(() => {
    loadRuns();
    providerApi
      .list()
      .then((res) => {
        setProviders(res.providers);
        const initial =
          res.providers.find((p) => p.configured) ||
          res.providers.find((p) => p.id === res.default_provider) ||
          res.providers[0];
        if (initial) {
          setSelectedProvider(initial.id);
          setSelectedModel(initial.default_model);
        }
      })
      .catch((err) => setError(extractApiError(err)));

    comparisonApi
      .presets()
      .then((list) => {
        setPresets(list);
        if (list.length > 0) {
          setSelectedPresetId(list[0].id);
          setScenarioType(list[0].scenario_type);
          setScenarioName(list[0].name);
          setQuestion(list[0].question);
        }
      })
      .catch((err) => setError(extractApiError(err)));

    conversationApi
      .list()
      .then((list) => {
        setConversations(list);
        if (list.length > 0) setSelectedConvId(list[0].id);
      })
      .catch(() => {});
  }, [loadRuns]);

  const currentProviderInfo = providers.find((p) => p.id === selectedProvider);
  const selectedPreset = presets.find((p) => p.id === selectedPresetId);

  const handlePresetChange = (id: string) => {
    setSelectedPresetId(id);
    const p = presets.find((x) => x.id === id);
    if (p) {
      setScenarioType(p.scenario_type);
      setScenarioName(p.name);
      setQuestion(p.question);
    }
  };

  const handleSeedPreset = async () => {
    if (!selectedPresetId) return;
    setSeeding(true);
    setError('');
    setSuccess('');
    try {
      const res = await comparisonApi.seedPreset(selectedPresetId);
      setSuccess(
        `Prepared preset memories in SQLite + ChromaDB (${res.memories_seeded} new memory records added).`
      );
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setSeeding(false);
    }
  };

  const handleRunComparison = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccess('');
    setRunning(true);
    try {
      const payload =
        sourceMode === 'conversation'
          ? {
              scenario_name: scenarioName,
              scenario_type: scenarioType,
              question,
              provider: selectedProvider,
              model: selectedModel || undefined,
              conversation_id: selectedConvId,
            }
          : {
              scenario_name: scenarioName,
              scenario_type: scenarioType,
              preset_id: selectedPresetId || undefined,
              question,
              provider: selectedProvider,
              model: selectedModel || undefined,
              context_messages: selectedPreset?.context_messages || [],
            };

      const res = await comparisonApi.run(payload);
      setLatestRun(res);
      setSuccess('Mode A vs Mode B comparison completed and saved.');
      const updated = await comparisonApi.list();
      setRuns(updated);
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setRunning(false);
    }
  };

  const handleDeleteRun = async (id: string) => {
    try {
      await comparisonApi.delete(id);
      setRuns((prev) => prev.filter((r) => r.id !== id));
      if (latestRun?.id === id) setLatestRun(null);
    } catch (err) {
      setError(extractApiError(err));
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">
          Token Consumption Comparison (Mode A vs Mode B)
        </h1>
        <p className="mt-0.5 text-sm text-slate-500">
          Compares sending full conversation history directly (Mode A) against sending EverRecall
          selective memories (Mode B) using the same provider, model, system rules, and question.
        </p>
      </div>

      {error && <ToastBanner type="error" message={error} onDismiss={() => setError('')} />}
      {success && <ToastBanner type="success" message={success} onDismiss={() => setSuccess('')} />}

      {/* Runner Form */}
      <Card className="p-5">
        <form onSubmit={handleRunComparison} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label className="block text-xs font-medium text-slate-700">LLM Provider</label>
              <select
                value={selectedProvider}
                onChange={(e) => {
                  const id = e.target.value;
                  setSelectedProvider(id);
                  const info = providers.find((p) => p.id === id);
                  if (info) setSelectedModel(info.default_model);
                }}
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                {providers.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.display_name} {p.configured ? '(Ready)' : '(Not Configured)'}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700">Model</label>
              <select
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                {(currentProviderInfo?.models || [selectedModel]).map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700">
                Baseline History Source
              </label>
              <select
                value={sourceMode}
                onChange={(e) => setSourceMode(e.target.value as 'preset' | 'conversation')}
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="preset">Reproducible Test Scenario</option>
                <option value="conversation" disabled={conversations.length === 0}>
                  Existing Conversation ({conversations.length})
                </option>
              </select>
            </div>
          </div>

          {sourceMode === 'preset' ? (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <select
                  value={selectedPresetId}
                  onChange={(e) => handlePresetChange(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium"
                >
                  {presets.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={handleSeedPreset}
                  loading={seeding}
                  icon={<Sparkles className="h-3.5 w-3.5" />}
                >
                  Seed Preset Memories
                </Button>
              </div>
              <p className="mt-1 text-xs font-medium text-blue-700">
                {scenarioType === 'same_conversation'
                  ? 'Scenario A (Same-Conversation Efficiency): Mode A gets full equivalent conversation history; Mode B gets selectively retrieved memories from that same info.'
                  : 'Scenario B (Cross-Conversation Memory Demo): Mode A gets zero prior history; Mode B retrieves persistent memories across conversations.'}
              </p>
              {selectedPreset && (
                <p className="text-xs text-slate-600">
                  {selectedPreset.description} ({selectedPreset.context_messages.length} baseline
                  messages).
                </p>
              )}
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-slate-700">
                  Select Conversation for Mode A Baseline History
                </label>
                <select
                  value={selectedConvId}
                  onChange={(e) => setSelectedConvId(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  {conversations.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.title} ({c.message_count} messages)
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">
                  Benchmark Scenario Type
                </label>
                <select
                  value={scenarioType}
                  onChange={(e) =>
                    setScenarioType(e.target.value as 'same_conversation' | 'cross_conversation')
                  }
                  className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value="same_conversation">
                    Scenario A · Same-Conversation Efficiency (Mode A gets conversation history)
                  </option>
                  <option value="cross_conversation">
                    Scenario B · Cross-Conversation Capability (Mode A gets zero prior history)
                  </option>
                </select>
              </div>
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-slate-700">
              Question Sent to Both Mode A &amp; Mode B
            </label>
            <input
              type="text"
              required
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3.5 py-2 text-sm"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs text-slate-500">
              {currentProviderInfo && !currentProviderInfo.configured
                ? `Unavailable: ${currentProviderInfo.unavailable_reason}`
                : 'Executes two real API calls (Mode A then Mode B) and persists measured usage.'}
            </span>
            <Button
              type="submit"
              loading={running}
              disabled={currentProviderInfo ? !currentProviderInfo.configured : false}
              icon={<Play className="h-4 w-4" />}
            >
              {running ? 'Running Comparison...' : 'Run Mode A vs Mode B'}
            </Button>
          </div>
        </form>
      </Card>

      {/* Latest Run Side-by-Side Results */}
      {latestRun && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-4 py-2.5 text-xs">
            <span className="font-medium text-slate-700">
              {latestRun.scenario_type === 'cross_conversation'
                ? 'Scenario B: Cross-Conversation Memory Capability Demo (Mode A had zero prior context; token delta reflects capability difference)'
                : 'Scenario A: Fair Same-Conversation Efficiency Comparison (both modes received equivalent source information)'}
            </span>
            <span
              className={`rounded-full px-2.5 py-0.5 font-medium ${
                latestRun.retrieval_success
                  ? 'bg-emerald-50 text-emerald-700'
                  : 'bg-amber-50 text-amber-800'
              }`}
            >
              {latestRun.retrieval_success
                ? `Retrieval succeeded (${latestRun.retrieved_memory_count} memories)`
                : 'Retrieval returned 0 memories (benchmark flagged)'}
            </span>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card className="p-4">
              <div className="flex items-center gap-1 text-xs font-medium text-slate-500">
                <span>Input Token Reduction</span>
                <Tooltip text="((Baseline Input Tokens - EverRecall Input Tokens) / Baseline Input Tokens) × 100" />
              </div>
              <p
                className={`mt-1.5 text-2xl font-semibold ${
                  latestRun.input_token_reduction_pct >= 0 ? 'text-blue-700' : 'text-amber-700'
                }`}
              >
                {latestRun.input_token_reduction_pct.toFixed(1)}%
              </p>
              <p className="mt-0.5 text-xs text-slate-500">
                {latestRun.baseline_input_tokens} → {latestRun.everrecall_input_tokens} input tok
              </p>
            </Card>

            <Card className="p-4">
              <p className="text-xs font-medium text-slate-500">Total Token Reduction</p>
              <p className="mt-1.5 text-2xl font-semibold text-slate-900">
                {latestRun.total_token_reduction_pct.toFixed(1)}%
              </p>
              <p className="mt-0.5 text-xs text-slate-500">
                {latestRun.baseline_total_tokens} → {latestRun.everrecall_total_tokens} total tok
              </p>
            </Card>

            <Card className="p-4">
              <p className="text-xs font-medium text-slate-500">Provider &amp; Model</p>
              <p className="mt-1.5 text-base font-semibold text-slate-900">
                {latestRun.provider.toUpperCase()} · {latestRun.model}
              </p>
              <p className="mt-0.5 text-xs text-slate-500">
                Usage source: {latestRun.everrecall_usage_source}
              </p>
            </Card>

            <Card className="p-4">
              <p className="text-xs font-medium text-slate-500">Latency (Mode A vs B)</p>
              <p className="mt-1.5 text-base font-semibold text-slate-900">
                {latestRun.baseline_latency_ms}ms vs {latestRun.everrecall_latency_ms}ms
              </p>
              <p className="mt-0.5 text-xs text-slate-500">
                Memory lookup: {latestRun.everrecall_retrieval_latency_ms}ms
              </p>
            </Card>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="p-5">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900">
                  Mode A: Without EverRecall (Full History)
                </h2>
                <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
                  {latestRun.baseline_usage_source}
                </span>
              </div>
              <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                <div>
                  <p className="text-slate-500">Input</p>
                  <p className="font-mono font-semibold text-slate-900">
                    {latestRun.baseline_input_tokens}
                  </p>
                </div>
                <div>
                  <p className="text-slate-500">Output</p>
                  <p className="font-mono font-semibold text-slate-900">
                    {latestRun.baseline_output_tokens}
                  </p>
                </div>
                <div>
                  <p className="text-slate-500">Total</p>
                  <p className="font-mono font-semibold text-slate-900">
                    {latestRun.baseline_total_tokens}
                  </p>
                </div>
              </div>
              <p className="mt-3 text-xs font-medium text-slate-500">
                Model Response ({latestRun.baseline_message_count} history messages sent):
              </p>
              <p className="mt-1 rounded-lg border border-slate-200 bg-white p-3 text-xs leading-relaxed text-slate-800">
                {latestRun.baseline_response}
              </p>
            </Card>

            <Card className="p-5">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900">
                  Mode B: With EverRecall (Selective Memory)
                </h2>
                <span className="rounded bg-blue-50 px-2 py-0.5 font-mono text-[11px] text-blue-700">
                  {latestRun.everrecall_usage_source}
                </span>
              </div>
              <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-blue-200 bg-blue-50/40 p-3 text-xs">
                <div>
                  <p className="text-slate-500">Input</p>
                  <p className="font-mono font-semibold text-slate-900">
                    {latestRun.everrecall_input_tokens}
                  </p>
                </div>
                <div>
                  <p className="text-slate-500">Output</p>
                  <p className="font-mono font-semibold text-slate-900">
                    {latestRun.everrecall_output_tokens}
                  </p>
                </div>
                <div>
                  <p className="text-slate-500">Total</p>
                  <p className="font-mono font-semibold text-slate-900">
                    {latestRun.everrecall_total_tokens}
                  </p>
                </div>
              </div>
              <p className="mt-3 text-xs font-medium text-slate-500">
                Model Response ({latestRun.retrieved_memory_count} retrieved memories sent):
              </p>
              <p className="mt-1 rounded-lg border border-slate-200 bg-white p-3 text-xs leading-relaxed text-slate-800">
                {latestRun.everrecall_response}
              </p>
            </Card>
          </div>
        </div>
      )}

      {/* Saved Comparison History */}
      <Card className="p-5">
        <div className="flex items-center gap-2">
          <BarChart3 className="h-4 w-4 text-blue-700" />
          <h2 className="text-base font-semibold text-slate-900">
            Saved Comparison Runs ({runs.length})
          </h2>
        </div>

        {runs.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500">
            No comparisons saved yet. Run a preset or conversation comparison above to record
            measurable token metrics.
          </p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead className="bg-slate-50 font-semibold uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2.5">Scenario</th>
                  <th className="px-3 py-2.5">Type</th>
                  <th className="px-3 py-2.5">Retrieval</th>
                  <th className="px-3 py-2.5">Provider / Model</th>
                  <th className="px-3 py-2.5">Baseline (In / Tot)</th>
                  <th className="px-3 py-2.5">EverRecall (In / Tot)</th>
                  <th className="px-3 py-2.5">Input Reduction</th>
                  <th className="px-3 py-2.5">Total Reduction</th>
                  <th className="px-3 py-2.5">Latency (A / B)</th>
                  <th className="px-3 py-2.5">Date</th>
                  <th className="px-3 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {runs.map((r) => (
                  <tr
                    key={r.id}
                    onClick={() => setLatestRun(r)}
                    className="cursor-pointer hover:bg-slate-50"
                  >
                    <td className="max-w-xs truncate px-3 py-2.5 font-medium text-slate-900">
                      {r.scenario_name}
                    </td>
                    <td className="px-3 py-2.5 text-slate-600">
                      {r.scenario_type === 'cross_conversation' ? 'Cross-Conv Demo' : 'Fair Efficiency'}
                    </td>
                    <td className="px-3 py-2.5">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          r.retrieval_success
                            ? 'bg-emerald-50 text-emerald-700'
                            : 'bg-amber-50 text-amber-800'
                        }`}
                      >
                        {r.retrieval_success ? `${r.retrieved_memory_count} hits` : '0 hits'}
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      {r.provider} · {r.model}
                    </td>
                    <td className="px-3 py-2.5 font-mono">
                      {r.baseline_input_tokens} / {r.baseline_total_tokens}
                    </td>
                    <td className="px-3 py-2.5 font-mono">
                      {r.everrecall_input_tokens} / {r.everrecall_total_tokens}
                    </td>
                    <td
                      className={`px-3 py-2.5 font-mono font-semibold ${
                        r.input_token_reduction_pct >= 0 ? 'text-blue-700' : 'text-amber-700'
                      }`}
                    >
                      {r.input_token_reduction_pct.toFixed(1)}%
                    </td>
                    <td className="px-3 py-2.5 font-mono">
                      {r.total_token_reduction_pct.toFixed(1)}%
                    </td>
                    <td className="px-3 py-2.5 font-mono">
                      {r.baseline_latency_ms}ms / {r.everrecall_latency_ms}ms
                    </td>
                    <td className="px-3 py-2.5 text-slate-500">
                      {formatFriendlyDateTime(r.created_at)}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDeleteRun(r.id);
                        }}
                        aria-label="Delete comparison run"
                        className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-600"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
