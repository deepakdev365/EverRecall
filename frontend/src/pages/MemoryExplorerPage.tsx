import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  BookmarkCheck,
  Calendar,
  Check,
  Edit3,
  FileText,
  History,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { CategoryBadge, EmptyState, StatusBadge } from '../components/StatusBadge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import { ConfirmDialog, Modal } from '../components/ui/Modal';
import { ToastBanner } from '../components/ui/ToastBanner';
import { Tooltip } from '../components/ui/Tooltip';
import { extractApiError, memoryApi } from '../services/api';
import type { Memory, MemorySource } from '../types';
import {
  formatFriendlyDate,
  formatFriendlyDateTime,
  getImportanceLabel,
  MEMORY_CATEGORIES,
} from '../utils/memoryLabels';

export function MemoryExplorerPage() {
  const [searchParams] = useSearchParams();
  const [memories, setMemories] = useState<Memory[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const [query, setQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState(searchParams.get('status') || '');

  // Create modal
  const [showCreate, setShowCreate] = useState(false);
  const [newCategory, setNewCategory] = useState('fact');
  const [newContent, setNewContent] = useState('');
  const [newImportance, setNewImportance] = useState(0.8);
  const [creating, setCreating] = useState(false);

  // Edit modal
  const [editing, setEditing] = useState<Memory | null>(null);
  const [editCategory, setEditCategory] = useState('fact');
  const [editContent, setEditContent] = useState('');
  const [editImportance, setEditImportance] = useState(0.8);
  const [editReason, setEditReason] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);

  // Delete confirmation
  const [deleteTarget, setDeleteTarget] = useState<Memory | null>(null);
  const [deleting, setDeleting] = useState(false);

  // Sources modal
  const [sourceTarget, setSourceTarget] = useState<Memory | null>(null);
  const [sources, setSources] = useState<MemorySource[]>([]);
  const [sourcesLoading, setSourcesLoading] = useState(false);

  const [reconciling, setReconciling] = useState(false);
  const [backfilling, setBackfilling] = useState(false);

  const loadMemories = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await memoryApi.list({
        category: categoryFilter || undefined,
        status: statusFilter || undefined,
        q: query.trim() || undefined,
      });
      setMemories(data);
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setLoading(false);
    }
  }, [categoryFilter, statusFilter, query]);

  useEffect(() => {
    loadMemories();
  }, [loadMemories]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError('');
    try {
      await memoryApi.create({
        category: newCategory,
        content: newContent,
        importance: newImportance,
      });
      setShowCreate(false);
      setNewContent('');
      setSuccess('New memory saved successfully.');
      await loadMemories();
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setCreating(false);
    }
  };

  const openEdit = (m: Memory) => {
    setEditing(m);
    setEditCategory(m.category);
    setEditContent(m.content);
    setEditImportance(m.importance);
    setEditReason('Updated information');
  };

  const handleEdit = async (e: FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    setSavingEdit(true);
    setError('');
    try {
      await memoryApi.update(editing.id, {
        category: editCategory,
        content: editContent,
        importance: editImportance,
        change_reason: editReason,
      });
      setEditing(null);
      setSuccess('Memory updated. Previous version preserved in Memory History.');
      await loadMemories();
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setSavingEdit(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setError('');
    try {
      await memoryApi.delete(deleteTarget.id);
      setDeleteTarget(null);
      setSuccess('Memory permanently removed.');
      await loadMemories();
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setDeleting(false);
    }
  };

  const handleConflict = async (
    id: string,
    action: 'confirm_update' | 'keep_both' | 'reject_new'
  ) => {
    setError('');
    try {
      await memoryApi.resolveConflict(id, action);
      setSuccess(
        action === 'confirm_update'
          ? 'Memory updated with your confirmation.'
          : action === 'keep_both'
            ? 'Kept both memories as active.'
            : 'Pending conflicting memory discarded.'
      );
      await loadMemories();
    } catch (err) {
      setError(extractApiError(err));
    }
  };

  const openSources = async (m: Memory) => {
    setSourceTarget(m);
    setSourcesLoading(true);
    try {
      const data = await memoryApi.sources(m.id);
      setSources(data);
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setSourcesLoading(false);
    }
  };

  const handleReconcile = async () => {
    setReconciling(true);
    setError('');
    setSuccess('');
    try {
      const res = await memoryApi.reconcileSync();
      setSuccess(
        `Vector sync checked ${res.checked_count} active memories: ${res.reindexed_count} re-indexed, ${res.deleted_vectors_cleaned} stale vectors removed.`
      );
      await loadMemories();
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setReconciling(false);
    }
  };

  const handleBackfill = async () => {
    setBackfilling(true);
    setError('');
    setSuccess('');
    try {
      const res = await memoryApi.backfill();
      setSuccess(
        `Scanned ${res.conversations_scanned} conversations (${res.messages_scanned} messages): ${res.memories_created} created, ${res.memories_updated} updated.`
      );
      await loadMemories();
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setBackfilling(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Saved Memories</h1>
          <p className="mt-0.5 text-sm text-slate-500">
            Browse, search, edit, or delete what EverRecall remembers about you (stored in SQLite + ChromaDB).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={handleBackfill}
            loading={backfilling}
            icon={<Sparkles className="h-3.5 w-3.5" />}
          >
            Scan Past Chats
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={handleReconcile}
            loading={reconciling}
            icon={<RefreshCw className="h-3.5 w-3.5" />}
          >
            Re-index Vectors
          </Button>
          <Button onClick={() => setShowCreate(true)} icon={<Plus className="h-4 w-4" />}>
            Add Memory
          </Button>
        </div>
      </div>

      {/* Search & Filters */}
      <Card className="p-4">
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search saved memories..."
              aria-label="Search saved memories"
              className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-700/15"
            />
          </div>
          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            aria-label="Filter by category"
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-blue-700 focus:outline-none"
          >
            <option value="">All categories</option>
            {MEMORY_CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by status"
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-blue-700 focus:outline-none"
          >
            <option value="">All saved statuses</option>
            <option value="active">Active</option>
            <option value="pending_confirmation">Needs Review</option>
            <option value="superseded">Replaced</option>
          </select>
        </div>
        <p className="mt-2 text-xs text-slate-400">
          Tip: Try searching for a topic like &ldquo;Python&rdquo;, &ldquo;university&rdquo;, or
          filter by category to narrow down results.
        </p>
      </Card>

      {error && <ToastBanner type="error" message={error} onDismiss={() => setError('')} />}
      {success && <ToastBanner type="success" message={success} onDismiss={() => setSuccess('')} />}

      {loading ? (
        <div className="grid gap-4 md:grid-cols-2">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="h-36 animate-pulse rounded-xl border border-slate-200 bg-white" />
          ))}
        </div>
      ) : memories.length === 0 ? (
        <EmptyState
          icon={<BookmarkCheck className="h-5 w-5" />}
          title={
            query || categoryFilter || statusFilter
              ? 'No memories match your current filters'
              : 'No memories saved yet'
          }
          description={
            query || categoryFilter || statusFilter
              ? 'Try clearing your search box or switching to "All categories" to see everything saved.'
              : 'Add a memory manually or start a conversation in AI Chat — EverRecall will automatically remember important details for you.'
          }
          action={
            query || categoryFilter || statusFilter ? (
              <Button
                variant="secondary"
                onClick={() => {
                  setQuery('');
                  setCategoryFilter('');
                  setStatusFilter('');
                }}
              >
                Clear filters
              </Button>
            ) : (
              <Button onClick={() => setShowCreate(true)} icon={<Plus className="h-4 w-4" />}>
                Add your first memory
              </Button>
            )
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {memories.map((m) => {
            const priority = getImportanceLabel(m.importance);
            return (
              <Card key={m.id} hover className="flex flex-col justify-between p-5">
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <CategoryBadge category={m.category} />
                      <StatusBadge status={m.status} />
                      <span
                        className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                          m.embedding_status === 'synced'
                            ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                            : m.embedding_status === 'failed'
                              ? 'border-red-200 bg-red-50 text-red-700'
                              : 'border-slate-200 bg-slate-100 text-slate-600'
                        }`}
                      >
                        Vector: {m.embedding_status === 'synced' ? 'indexed' : m.embedding_status}
                      </span>
                    </div>
                    <span
                      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${priority.tone}`}
                    >
                      {priority.label}
                    </span>
                  </div>

                  <p className="mt-3 text-sm font-medium leading-relaxed text-slate-900">
                    {m.content}
                  </p>

                  {(m.source_conversation_title || m.source_excerpt) && (
                    <div className="mt-2 rounded-lg border border-slate-100 bg-slate-50 px-3 py-1.5 text-[11px] text-slate-600">
                      {m.source_conversation_title && (
                        <p>
                          <span className="font-medium text-slate-700">Conversation:</span>{' '}
                          {m.source_conversation_title}
                        </p>
                      )}
                      {m.source_excerpt && (
                        <p className="mt-0.5 truncate text-slate-500" title={m.source_excerpt}>
                          <span className="font-medium text-slate-700">Message:</span> &ldquo;
                          {m.source_excerpt}&rdquo;
                        </p>
                      )}
                    </div>
                  )}

                  {m.conflict_reason && (
                    <p className="mt-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-600">
                      <strong>Update note:</strong> {m.conflict_reason}
                    </p>
                  )}

                  {m.status === 'pending_confirmation' && (
                    <div className="mt-3 flex flex-wrap gap-1.5 rounded-lg border border-amber-200 bg-amber-50 p-2.5">
                      <Button
                        size="sm"
                        onClick={() => handleConflict(m.id, 'confirm_update')}
                        icon={<Check className="h-3 w-3" />}
                      >
                        Confirm Update
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => handleConflict(m.id, 'keep_both')}
                      >
                        Keep Both
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => handleConflict(m.id, 'reject_new')}
                        icon={<X className="h-3 w-3" />}
                      >
                        Discard
                      </Button>
                    </div>
                  )}
                </div>

                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                  <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
                    <span className="inline-flex items-center gap-1">
                      <Calendar className="h-3.5 w-3.5 text-slate-400" />
                      Saved {formatFriendlyDate(m.created_at)}
                    </span>
                    <span>·</span>
                    <span>
                      Updated {formatFriendlyDate(m.updated_at)}
                      {m.current_version > 1 ? ` (${m.current_version} versions)` : ''}
                    </span>
                  </div>

                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => openSources(m)}
                      title="View original source"
                      aria-label="View original source"
                      className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                    >
                      <FileText className="h-3.5 w-3.5" /> Source
                    </button>
                    <Link
                      to={`/memories/${m.id}/history`}
                      title="View version history"
                      className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                    >
                      <History className="h-3.5 w-3.5" /> History
                    </Link>
                    <button
                      type="button"
                      onClick={() => openEdit(m)}
                      title="Edit memory"
                      aria-label="Edit memory"
                      className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                    >
                      <Edit3 className="h-3.5 w-3.5" /> Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(m)}
                      title="Delete memory"
                      aria-label="Delete memory"
                      className="rounded-md p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {/* Create Memory Modal */}
      <Modal
        open={showCreate}
        onClose={() => setShowCreate(false)}
        title="Add a Saved Memory"
        subtitle="Save a fact, goal, or preference that you want your AI to remember across conversations."
      >
        <form onSubmit={handleCreate} className="space-y-4">
          <div>
            <label htmlFor="create-cat" className="block text-sm font-medium text-slate-700">
              Category
            </label>
            <select
              id="create-cat"
              value={newCategory}
              onChange={(e) => setNewCategory(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus:border-blue-700 focus:outline-none"
            >
              {MEMORY_CATEGORIES.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="create-content" className="block text-sm font-medium text-slate-700">
              What should EverRecall remember?
            </label>
            <textarea
              id="create-content"
              required
              minLength={3}
              rows={3}
              value={newContent}
              onChange={(e) => setNewContent(e.target.value)}
              placeholder="Example: I prefer concise answers with Python code examples."
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-700 focus:outline-none"
            />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <label htmlFor="create-imp" className="text-sm font-medium text-slate-700">
                Priority: {getImportanceLabel(newImportance).label}
              </label>
              <Tooltip text="Higher-priority memories are favored when multiple facts match your question." />
            </div>
            <input
              id="create-imp"
              type="range"
              min={0.2}
              max={1.0}
              step={0.1}
              value={newImportance}
              onChange={(e) => setNewImportance(parseFloat(e.target.value))}
              className="mt-1.5 w-full accent-blue-700"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setShowCreate(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={creating}>
              Save Memory
            </Button>
          </div>
        </form>
      </Modal>

      {/* Edit Memory Modal */}
      <Modal
        open={Boolean(editing)}
        onClose={() => setEditing(null)}
        title="Edit Saved Memory"
        subtitle="Updating this memory saves a new version in Memory History so earlier versions are never lost."
      >
        <form onSubmit={handleEdit} className="space-y-4">
          <div>
            <label htmlFor="edit-cat" className="block text-sm font-medium text-slate-700">
              Category
            </label>
            <select
              id="edit-cat"
              value={editCategory}
              onChange={(e) => setEditCategory(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            >
              {MEMORY_CATEGORIES.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="edit-content" className="block text-sm font-medium text-slate-700">
              Memory Content
            </label>
            <textarea
              id="edit-content"
              required
              minLength={3}
              rows={3}
              value={editContent}
              onChange={(e) => setEditContent(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="edit-imp" className="block text-sm font-medium text-slate-700">
              Priority: {getImportanceLabel(editImportance).label}
            </label>
            <input
              id="edit-imp"
              type="range"
              min={0.2}
              max={1.0}
              step={0.1}
              value={editImportance}
              onChange={(e) => setEditImportance(parseFloat(e.target.value))}
              className="mt-1.5 w-full accent-blue-700"
            />
          </div>
          <div>
            <label htmlFor="edit-reason" className="block text-sm font-medium text-slate-700">
              Why are you updating this?
            </label>
            <input
              id="edit-reason"
              type="text"
              required
              minLength={2}
              value={editReason}
              onChange={(e) => setEditReason(e.target.value)}
              placeholder="e.g., Switched to a new programming language"
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setEditing(null)}>
              Cancel
            </Button>
            <Button type="submit" loading={savingEdit}>
              Save Changes
            </Button>
          </div>
        </form>
      </Modal>

      {/* Source Provenance Modal */}
      <Modal
        open={Boolean(sourceTarget)}
        onClose={() => setSourceTarget(null)}
        title="Where This Memory Came From"
        subtitle={sourceTarget?.content}
      >
        <div className="max-h-80 space-y-3 overflow-y-auto">
          {sourcesLoading ? (
            <p className="text-sm text-slate-500">Loading source details...</p>
          ) : sources.length === 0 ? (
            <p className="text-sm text-slate-500">No original conversation source was recorded.</p>
          ) : (
            sources.map((src) => (
              <div
                key={src.id}
                className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                  <span className="font-medium text-slate-700">
                    Conversation: {src.conversation_title || 'Added manually'}
                  </span>
                  <span>{formatFriendlyDateTime(src.extraction_timestamp)}</span>
                </div>
                {src.source_excerpt && (
                  <p className="mt-2 rounded border border-slate-200 bg-white px-3 py-2 text-xs italic text-slate-700">
                    &ldquo;{src.source_excerpt}&rdquo;
                  </p>
                )}
              </div>
            ))
          )}
        </div>
      </Modal>

      {/* Delete Confirmation Dialog */}
      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        onConfirm={confirmDelete}
        title="Delete this saved memory?"
        message={`Are you sure you want to delete "${deleteTarget?.content}"?`}
        confirmLabel="Delete Memory"
        loading={deleting}
        note="This removes the memory from your AI's recall immediately and cannot be undone."
      />
    </div>
  );
}
