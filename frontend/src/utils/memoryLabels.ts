export interface CategoryMeta {
  value: string;
  label: string;
  description: string;
}

export const MEMORY_CATEGORIES: CategoryMeta[] = [
  {
    value: 'fact',
    label: 'Personal Information',
    description: 'Background details, role, location, or key facts about you.',
  },
  {
    value: 'education',
    label: 'Education',
    description: 'Degrees, schools, coursework, and academic background.',
  },
  {
    value: 'project',
    label: 'Work and Projects',
    description: 'Active work, software projects, or initiatives you are building.',
  },
  {
    value: 'preference',
    label: 'Preferences',
    description: 'Tools, styles, workflows, and personal likes or dislikes.',
  },
  {
    value: 'skill',
    label: 'Skills',
    description: 'Languages, frameworks, domain expertise, and capabilities.',
  },
  {
    value: 'goal',
    label: 'Goals',
    description: 'Short-term or long-term objectives you are working toward.',
  },
  {
    value: 'decision',
    label: 'Important Decisions',
    description: 'Choices and commitments made during conversations.',
  },
  {
    value: 'learning',
    label: 'Currently Learning',
    description: 'Topics, technologies, or subjects you are studying.',
  },
  {
    value: 'temporary',
    label: 'Temporary Information',
    description: 'Short-term reminders, deadlines, or current focus items.',
  },
  {
    value: 'other',
    label: 'Other Notes',
    description: 'General useful facts that do not fit another category.',
  },
];

const CATEGORY_MAP = new Map(MEMORY_CATEGORIES.map((c) => [c.value, c]));

export function getCategoryLabel(category: string): string {
  return CATEGORY_MAP.get(category)?.label ?? category;
}

export function getCategoryDescription(category: string): string {
  return CATEGORY_MAP.get(category)?.description ?? '';
}

export function getImportanceLabel(importance: number): { label: string; tone: string } {
  if (importance >= 0.8) {
    return { label: 'High priority', tone: 'text-blue-700 bg-blue-50 border-blue-200' };
  }
  if (importance >= 0.5) {
    return { label: 'Standard', tone: 'text-slate-700 bg-slate-100 border-slate-200' };
  }
  return { label: 'Low priority', tone: 'text-slate-500 bg-slate-50 border-slate-200' };
}

export function getChangeTypeLabel(changeType: string): string {
  const labels: Record<string, string> = {
    created: 'Saved',
    user_edited: 'Edited by you',
    conflict_resolved: 'Auto-updated from chat',
    restored: 'Restored from history',
    updated: 'Updated',
  };
  return labels[changeType] || changeType.replace(/_/g, ' ');
}

export function getStatusLabel(status: string): string {
  const labels: Record<string, string> = {
    active: 'Active',
    pending_confirmation: 'Needs Review',
    superseded: 'Replaced',
    deleted: 'Removed',
    synced: 'Ready',
    pending: 'Preparing',
    failed: 'Needs Sync',
  };
  return labels[status] || status.replace(/_/g, ' ');
}

export function formatFriendlyDate(iso: string | null | undefined): string {
  if (!iso) return 'Unknown';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return 'Unknown';
  return d.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

export function formatFriendlyDateTime(iso: string | null | undefined): string {
  if (!iso) return 'Unknown';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return 'Unknown';
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}

export function formatRelevanceLabel(similarity: number): string {
  if (similarity >= 0.7) return 'Strong match';
  if (similarity >= 0.45) return 'Relevant match';
  if (similarity >= 0.25) return 'Helpful context';
  return 'Low match';
}
