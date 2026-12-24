import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  ArrowRight,
  Brain,
  ClipboardCheck,
  Clock,
  FileDown,
  FileText,
  HelpCircle,
  Layers,
  ScanLine,
  Upload,
} from 'lucide-react'
import DisclaimerBanner from '../components/DisclaimerBanner'
import StatusBadge from '../components/StatusBadge'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../components/ToastContext'
import { downloadPdfReport, getDashboardStats } from '../services/api'

function formatDate(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  } catch {
    return iso
  }
}

export default function DashboardPage() {
  const { user } = useAuth()
  const { showToast } = useToast()
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    getDashboardStats()
      .then((data) => {
        if (active) setStats(data)
      })
      .catch((err) => {
        if (active) setError(err?.response?.data?.detail || 'Failed to load dashboard statistics.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  async function handlePdf(sessionId) {
    try {
      await downloadPdfReport(sessionId)
      showToast('PDF report downloaded.', 'success')
    } catch {
      showToast('Failed to download PDF report.', 'error')
    }
  }

  const kpis = [
    {
      label: 'MRI Images Analyzed',
      value: stats?.images_analyzed ?? 0,
      sub: `${stats?.analyzed_sessions ?? 0} analyzed session(s)`,
      icon: Layers,
      tone: 'bg-clinical-50 text-clinical-700 ring-clinical-200/60',
    },
    {
      label: 'Potentially Abnormal',
      value: stats?.potentially_abnormal ?? 0,
      sub: 'Flagged by AI model',
      icon: AlertCircle,
      tone: 'bg-red-50 text-red-700 ring-red-200/60',
    },
    {
      label: 'Uncertain Predictions',
      value: stats?.uncertain ?? 0,
      sub: 'Confidence below threshold',
      icon: HelpCircle,
      tone: 'bg-amber-50 text-amber-700 ring-amber-200/60',
    },
    {
      label: 'Requires Human Review',
      value: stats?.requires_human_review ?? 0,
      sub: 'Abnormal + uncertain combined',
      icon: ClipboardCheck,
      tone: 'bg-navy-50 text-navy-800 ring-navy-200/70',
    },
  ]

  const recent = stats?.recent_sessions || []

  return (
    <div className="space-y-6">
      <section className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-navy-900 via-navy-800 to-clinical-800 p-6 text-white shadow-lg sm:p-8">
        <div className="absolute -right-12 -top-12 h-56 w-56 rounded-full bg-clinical-400/15 blur-2xl" />
        <div className="relative flex flex-col gap-6 md:flex-row md:items-center md:justify-between">
          <div className="max-w-2xl space-y-3">
            <div className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-sky-100 ring-1 ring-white/20">
              <Brain className="h-3.5 w-3.5" aria-hidden="true" />
              Welcome back, {user?.full_name || user?.username}
              {user?.username ? ` (@${user.username})` : ''}
            </div>
            <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
              Brain MRI Review Assistant
            </h1>
            <p className="text-sm leading-relaxed text-sky-100/90 sm:text-base">
              Upload single MRI images or multi-image batches (up to 50 images, folder, or ZIP)
              for local PyTorch inference, Grad-CAM inspection, cautious Groq review summaries,
              and simulated human verification — persisted securely in SQLite.
            </p>
            <div className="flex flex-wrap gap-3 pt-2">
              <Link
                to="/upload"
                className="inline-flex items-center gap-2 rounded-xl bg-white px-5 py-2.5 text-sm font-semibold text-navy-900 shadow-sm transition hover:bg-clinical-50"
              >
                <Upload className="h-4 w-4 text-clinical-700" aria-hidden="true" />
                New MRI Analysis
              </Link>
              <Link
                to="/history"
                className="inline-flex items-center gap-2 rounded-xl bg-white/10 px-4 py-2.5 text-sm font-medium text-white ring-1 ring-white/25 transition hover:bg-white/20"
              >
                Analysis History
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            </div>
          </div>
          <div className="hidden md:flex flex-col items-center justify-center rounded-2xl bg-white/10 p-5 ring-1 ring-white/15">
            <Brain className="h-10 w-10 text-sky-100" aria-hidden="true" />
            <p className="mt-3 text-xs font-semibold">Human-in-the-Loop</p>
            <p className="mt-0.5 text-[11px] text-sky-100/80">Simulated Review</p>
          </div>
        </div>
      </section>

      <DisclaimerBanner />

      {error && (
        <div role="alert" className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error}
        </div>
      )}

      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {kpis.map(({ label, value, sub, icon: Icon, tone }) => (
          <div key={label} className="card-hover p-5">
            <div className="flex items-start justify-between">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-navy-500">
                  {label}
                </p>
                <p className="mt-2 text-3xl font-bold text-navy-900">
                  {loading ? '—' : value}
                </p>
                <p className="mt-1 text-xs text-navy-500">{sub}</p>
              </div>
              <div className={`flex h-11 w-11 items-center justify-center rounded-2xl ring-1 ${tone}`}>
                <Icon className="h-5 w-5" aria-hidden="true" />
              </div>
            </div>
          </div>
        ))}
      </section>

      <section className="card overflow-hidden">
        <div className="flex flex-col gap-2 border-b border-navy-100 px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-bold text-navy-900">Recent Analysis Sessions</h2>
            <p className="text-xs text-navy-500">
              Your private SQLite-persisted MRI analysis batches and slice series.
            </p>
          </div>
          <Link to="/upload" className="btn-secondary text-xs">
            <Upload className="h-3.5 w-3.5" aria-hidden="true" />
            New Batch
          </Link>
        </div>

        {loading ? (
          <div className="p-10 text-center text-sm text-navy-500">Loading your statistics...</div>
        ) : recent.length === 0 ? (
          <div className="flex flex-col items-center justify-center gap-3 px-6 py-14 text-center">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-clinical-50 text-clinical-600">
              <ScanLine className="h-7 w-7" aria-hidden="true" />
            </div>
            <h3 className="text-sm font-semibold text-navy-900">No analysis sessions yet</h3>
            <p className="max-w-md text-xs text-navy-500">
              Upload one or more brain MRI images, a folder, or a ZIP archive to run batch
              screening with Grad-CAM overlays and Groq review summaries.
            </p>
            <Link to="/upload" className="btn-primary mt-1">
              <Upload className="h-4 w-4" aria-hidden="true" />
              Start New MRI Analysis
            </Link>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-navy-100 text-left text-sm">
              <thead className="bg-navy-50/60 text-xs font-semibold uppercase tracking-wide text-navy-500">
                <tr>
                  <th className="px-6 py-3">Session</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Images</th>
                  <th className="px-4 py-3">Needs Review</th>
                  <th className="px-4 py-3">Review Status</th>
                  <th className="px-4 py-3">Created</th>
                  <th className="px-6 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-navy-100/70 bg-white">
                {recent.map((s) => {
                  const statusKey =
                    s.status !== 'analyzed'
                      ? 'Pending'
                      : s.abnormal_count > 0
                        ? 'Potentially Abnormal'
                        : s.uncertain_count > 0
                          ? 'Uncertain'
                          : 'Not Flagged'
                  return (
                    <tr key={s.id} className="hover:bg-clinical-50/35">
                      <td className="px-6 py-3.5">
                        <p className="font-semibold text-navy-900">{s.session_name}</p>
                        <p className="text-[11px] text-navy-500">ID: {s.id.slice(0, 8)}</p>
                      </td>
                      <td className="px-4 py-3.5 text-xs font-medium text-navy-700">
                        {s.collection_type}
                      </td>
                      <td className="px-4 py-3.5 font-semibold text-navy-800">
                        {s.analyzed_count || s.total_images}
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge
                          status={statusKey}
                          label={`${s.requires_human_review_count || 0} Need Review`}
                          size="sm"
                        />
                      </td>
                      <td className="px-4 py-3.5 text-xs font-medium text-navy-700">
                        {s.review_status}
                      </td>
                      <td className="px-4 py-3.5 text-xs text-navy-500">
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                          {formatDate(s.created_at)}
                        </span>
                      </td>
                      <td className="px-6 py-3.5 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <Link
                            to={`/viewer/${s.id}`}
                            className="rounded-lg border border-clinical-200 bg-clinical-50 px-2.5 py-1.5 text-xs font-semibold text-clinical-700 hover:bg-clinical-100"
                          >
                            View
                          </Link>
                          <Link
                            to={`/summary/${s.id}`}
                            className="rounded-lg border border-navy-200 bg-white px-2 py-1.5 text-xs text-navy-700 hover:bg-navy-50"
                            title="AI Review Summary"
                          >
                            <FileText className="h-3.5 w-3.5" />
                          </Link>
                          <button
                            onClick={() => handlePdf(s.id)}
                            className="rounded-lg border border-navy-200 bg-white px-2 py-1.5 text-xs text-navy-700 hover:bg-navy-50"
                            title="Download PDF Report"
                          >
                            <FileDown className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
