import { AlertCircle, CheckCircle2, HelpCircle, XCircle, Clock } from 'lucide-react'

const STYLES = {
  'Potentially Abnormal': {
    bg: 'bg-red-50 border-red-200 text-red-800',
    dot: 'bg-red-500',
    icon: AlertCircle,
  },
  flagged: {
    bg: 'bg-red-50 border-red-200 text-red-800',
    dot: 'bg-red-500',
    icon: AlertCircle,
  },
  Uncertain: {
    bg: 'bg-amber-50 border-amber-200 text-amber-800',
    dot: 'bg-amber-500',
    icon: HelpCircle,
  },
  uncertain: {
    bg: 'bg-amber-50 border-amber-200 text-amber-800',
    dot: 'bg-amber-500',
    icon: HelpCircle,
  },
  'Not Flagged': {
    bg: 'bg-emerald-50 border-emerald-200 text-emerald-800',
    dot: 'bg-emerald-500',
    icon: CheckCircle2,
  },
  normal: {
    bg: 'bg-emerald-50 border-emerald-200 text-emerald-800',
    dot: 'bg-emerald-500',
    icon: CheckCircle2,
  },
  'Analysis Failed': {
    bg: 'bg-slate-100 border-slate-300 text-slate-700',
    dot: 'bg-slate-500',
    icon: XCircle,
  },
  Pending: {
    bg: 'bg-slate-50 border-slate-200 text-slate-600',
    dot: 'bg-slate-400',
    icon: Clock,
  },
}

export default function StatusBadge({ status = 'Pending', label, showIcon = true, size = 'md' }) {
  const cfg = STYLES[status] || STYLES.Pending
  const Icon = cfg.icon
  const sizeClass =
    size === 'sm' ? 'px-2 py-0.5 text-[11px] gap-1' : 'px-2.5 py-1 text-xs gap-1.5'

  return (
    <span
      className={`inline-flex items-center rounded-full border font-semibold whitespace-nowrap ${cfg.bg} ${sizeClass}`}
    >
      {showIcon ? (
        <Icon
          className={size === 'sm' ? 'h-3 w-3 shrink-0' : 'h-3.5 w-3.5 shrink-0'}
          aria-hidden="true"
        />
      ) : (
        <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${cfg.dot}`} aria-hidden="true" />
      )}
      <span>{label || status}</span>
    </span>
  )
}
