import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowRight, FileText, GitCompare, History, RotateCcw } from 'lucide-react';
import { CategoryBadge, EmptyState, StatusBadge } from '../components/StatusBadge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import { ConfirmDialog } from '../components/ui/Modal';
import { ToastBanner } from '../components/ui/ToastBanner';
import { extractApiError, memoryApi } from '../services/api';
import type { Memory, MemorySource, MemoryVersion, MemoryVersionDiff } from '../types';
import {
  formatFriendlyDateTime,
  getChangeTypeLabel,
} from '../utils/memoryLabels';

export function MemoryHistoryPage() {
  const { memoryId } = useParams();
  const navigate = useNavigate();

  const [memories, setMemories] = useState<Memory[]>([]);
  const [selectedId, setSelectedId] = useState<string>(memoryId || '');
  const [versions, setVersions] = useState<MemoryVersion[]>([]);
  const [sources, setSources] = useState<MemorySource[]>([]);
  const [diff, setDiff] = useState<MemoryVersionDiff | null>(null);
  const [fromVer, setFromVer] = useState<number>(1);
  const [toVer, setToVer] = useState<number>(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  // Restore confirmation modal
  const [restoreTarget, setRestoreTarget] = useState<MemoryVersion | null>(null);
  const [restoring, setRestoring] = useState(false);

  useEffect(() => {
    memoryApi
      .list()
      .then((list) => {
        setMemories(list);
        if (!memoryId && list.length > 0) {
          setSelectedId(list[0].id);
        }
      })
      .catch((err) => setError(extractApiError(err)))
      .finally(() => setLoading(false));
  }, [memoryId]);

  const loadHistory = useCallback(async (id: string) => {
    if (!id) return;
    setError('');
    setDiff(null);
    try {
      const [vers, srcs] = await Promise.all([memoryApi.versions(id), memoryApi.sources(id)]);
      setVersions(vers);
      setSources(srcs);
      if (vers.length >= 2) {
        setFromVer(vers[1].version_number);
        setToVer(vers[0].version_number);
        // Automatically load latest change comparison so non-technical users immediately see what changed
        const autoDiff = await memoryApi.compareVersions(
          id,
          vers[1].version_number,
          vers[0].version_number
        );
        setDiff(autoDiff);
      } else if (vers.length === 1) {
        setFromVer(vers[0].version_number);
        setToVer(vers[0].version_number);
      }
    } catch (err) {
      setError(extractApiError(err));
    }
  }, []);

  useEffect(() => {
    if (selectedId) {
      loadHistory(selectedId);
    }
  }, [selectedId, loadHistory]);

  const handleSelect = (id: string) => {
    setSuccess('');
    setSelectedId(id);
    navigate(`/memories/${id}/history`);
  };

  const handleCompare = async () => {
    if (!selectedId) return;
    setError('');
    try {
      const res = await memoryApi.compareVersions(selectedId, fromVer, toVer);
      setDiff(res);
    } catch (err) {
      setError(extractApiError(err));
    }
  };

  const confirmRestore = async () => {
    if (!selectedId || !restoreTarget) return;
    setRestoring(true);
    setError('');
    try {
      await memoryApi.restore(
        selectedId,
        restoreTarget.version_number,
        `Restored earlier information from entry #${restoreTarget.version_number}`
      );
      setRestoreTarget(null);
      setSuccess(
        `Restored earlier information as a new current entry without deleting existing history.`
      );
      const list = await memoryApi.list();
      setMemories(list);
      await loadHistory(selectedId);
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setRestoring(false);
    }
  };

  const selectedMemory = memories.find((m) => m.id === selectedId);
  const originalSource = sources.length > 0 ? sources[sources.length - 1] : null;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Memory History</h1>
        <p className="mt-0.5 text-sm text-slate-500">
          See how each memory changed over time, where it started, and restore earlier versions
          safely.
        </p>
      </div>

      {error && <ToastBanner type="error" message={error} onDismiss={() => setError('')} />}
      {success && <ToastBanner type="success" message={success} onDismiss={() => setSuccess('')} />}

      {loading ? (
        <div className="h-48 animate-pulse rounded-xl border border-slate-200 bg-white" />
      ) : memories.length === 0 ? (
        <EmptyState
          icon={<History className="h-5 w-5" />}
          title="No memory history yet"
          description="Once EverRecall saves or updates memories from your chats, you can inspect every change here."
          action={
            <Link
              to="/chat"
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white"
            >
              Start a conversation
            </Link>
          }
        />
      ) : (
        <div className="grid gap-5 lg:grid-cols-3">
          {/* Left Memory Selector */}
          <Card className="overflow-hidden">
            <div className="border-b border-slate-200 bg-slate-50 px-4 py-3 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Saved Memories ({memories.length})
            </div>
            <div className="max-h-[38rem] divide-y divide-slate-100 overflow-y-auto">
              {memories.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => handleSelect(m.id)}
                  className={`block w-full px-4 py-3.5 text-left text-sm transition-colors ${
                    selectedId === m.id ? 'bg-blue-50/70' : 'hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <CategoryBadge category={m.category} />
                    <span className="text-xs font-medium text-slate-500">
                      {m.current_version} {m.current_version === 1 ? 'entry' : 'versions'}
                    </span>
                  </div>
                  <p className="mt-2 line-clamp-2 font-medium text-slate-900">{m.content}</p>
                </button>
              ))}
            </div>
          </Card>

          {/* Right Comparison, Original Source & Timeline */}
          <div className="space-y-4 lg:col-span-2">
            {selectedMemory && (
              <Card className="p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <CategoryBadge category={selectedMemory.category} />
                    <StatusBadge status={selectedMemory.status} />
                  </div>

                  {versions.length >= 2 && (
                    <div className="flex items-center gap-2 text-xs">
                      <select
                        value={fromVer}
                        onChange={(e) => setFromVer(Number(e.target.value))}
                        aria-label="Compare from version"
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                      >
                        {versions.map((v) => (
                          <option key={v.id} value={v.version_number}>
                            Version {v.version_number}
                          </option>
                        ))}
                      </select>
                      <ArrowRight className="h-3.5 w-3.5 text-slate-400" />
                      <select
                        value={toVer}
                        onChange={(e) => setToVer(Number(e.target.value))}
                        aria-label="Compare to version"
                        className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
                      >
                        {versions.map((v) => (
                          <option key={v.id} value={v.version_number}>
                            Version {v.version_number}
                          </option>
                        ))}
                      </select>
                      <Button
                        size="sm"
                        onClick={handleCompare}
                        icon={<GitCompare className="h-3.5 w-3.5" />}
                      >
                        Compare
                      </Button>
                    </div>
                  )}
                </div>

                <p className="mt-3 text-base font-semibold text-slate-900">
                  {selectedMemory.content}
                </p>

                {originalSource && (
                  <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                    <div className="flex items-center gap-1.5 font-semibold text-slate-700">
                      <FileText className="h-3.5 w-3.5 text-blue-700" />
                      Original Source:{' '}
                      <span>{originalSource.conversation_title || 'Added manually'}</span>
                    </div>
                    {originalSource.source_excerpt && (
                      <p className="mt-1 italic text-slate-600">
                        &ldquo;{originalSource.source_excerpt}&rdquo;
                      </p>
                    )}
                  </div>
                )}
              </Card>
            )}

            {/* Plain-English Change Comparison */}
            {diff && (
              <Card className="p-5">
                <h2 className="text-sm font-semibold text-slate-900">What Changed</h2>
                <div className="mt-3 grid gap-3 sm:grid-cols-2">
                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
                    <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      Previous information
                    </span>
                    <p className="mt-1.5 text-sm text-slate-800">
                      &ldquo;{diff.from_version.content}&rdquo;
                    </p>
                    <p className="mt-2 text-xs text-slate-500">
                      Saved {formatFriendlyDateTime(diff.from_version.created_at)}
                    </p>
                  </div>
                  <div className="rounded-lg border border-blue-200 bg-blue-50/50 p-3.5">
                    <span className="text-xs font-semibold uppercase tracking-wider text-blue-700">
                      Updated information
                    </span>
                    <p className="mt-1.5 text-sm font-medium text-slate-900">
                      &ldquo;{diff.to_version.content}&rdquo;
                    </p>
                    <p className="mt-2 text-xs text-slate-600">
                      <strong>Why it changed:</strong> {diff.to_version.change_reason}
                    </p>
                  </div>
                </div>
              </Card>
            )}

            {/* Chronological Version Cards */}
            <Card className="p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Complete Timeline ({versions.length})
                  </h2>
                  <p className="text-xs text-slate-500">
                    Every update is kept safely. Restoring an older entry adds a new update on top.
                  </p>
                </div>
              </div>

              <div className="mt-4 space-y-3">
                {versions.map((v) => {
                  const isCurrent = selectedMemory?.current_version === v.version_number;
                  return (
                    <div
                      key={v.id}
                      className={`rounded-xl border p-4 transition-colors ${
                        isCurrent
                          ? 'border-blue-300 bg-blue-50/30'
                          : 'border-slate-200 bg-white'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded-md bg-slate-900 px-2 py-0.5 text-xs font-medium text-white">
                            {isCurrent ? 'Current version' : `Earlier version #${v.version_number}`}
                          </span>
                          <span className="rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                            {getChangeTypeLabel(v.change_type)}
                          </span>
                          <CategoryBadge category={v.category} />
                        </div>

                        <div className="flex items-center gap-3">
                          <span className="text-xs text-slate-500">
                            {formatFriendlyDateTime(v.created_at)}
                          </span>
                          {!isCurrent && (
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => setRestoreTarget(v)}
                              icon={<RotateCcw className="h-3.5 w-3.5" />}
                            >
                              Restore this version
                            </Button>
                          )}
                        </div>
                      </div>

                      <p className="mt-2.5 text-sm font-medium text-slate-900">{v.content}</p>
                      <p className="mt-1 text-xs text-slate-500">
                        <strong>Reason:</strong> {v.change_reason}
                      </p>
                    </div>
                  );
                })}
              </div>
            </Card>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(restoreTarget)}
        onClose={() => setRestoreTarget(null)}
        onConfirm={confirmRestore}
        title="Restore this earlier version?"
        message={`EverRecall will set your current memory back to: "${restoreTarget?.content}"`}
        confirmLabel="Restore Version"
        variant="accent"
        loading={restoring}
        note="Restoring an older version creates a new history entry rather than deleting the existing history."
      />
    </div>
  );
}
