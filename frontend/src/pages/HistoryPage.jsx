import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ChevronLeft,
  ChevronRight,
  FileDown,
  History,
  Loader2,
  Search,
  Trash2,
  Upload,
} from 'lucide-react'
import { useToast } from '../components/ToastContext'
import { DECISION_OPTIONS } from './HumanVerificationPage'
import { deleteAnalysis, downloadPdfReport, getAnalysisHistory } from '../services/api'

export default function HistoryPage() {
  const { showToast } = useToast()

  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [totalPages, setTotalPages] = useState(1)
  const [loading, setLoading] = useState(true)

  const [search, setSearch] = useState('')
  const [reviewStatus, setReviewStatus] = useState('all')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [confirmDeleteId, setConfirmDeleteId] = useState(null)

  const loadHistory = useCallback(async () => {
    setLoading(true)
    try {
      const res = await getAnalysisHistory({
        search: search.trim(),
        review_status: reviewStatus,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        page,
        page_size: 10,
      })
      setItems(res.items || [])
      setTotal(res.total || 0)
      setTotalPages(res.total_pages || 1)
    } catch (err) {
      showToast(err?.response?.data?.detail || 'Failed to load history.', 'error')
    } finally {
      setLoading(false)
    }
  }, [search, reviewStatus, dateFrom, dateTo, page, showToast])

  useEffect(() => {
    loadHistory()
  }, [loadHistory])

  async function handleConfirmDelete() {
    if (!confirmDeleteId) return
    try {
      await deleteAnalysis(confirmDeleteId)
      showToast('Analysis session deleted.', 'success')
      setConfirmDeleteId(null)
      loadHistory()
    } catch (err) {
      showToast(err?.response?.data?.detail || 'Could not delete session.', 'error')
    }
  }

  async function handlePdf(id) {
    try {
      await downloadPdfReport(id)
      showToast('PDF report downloaded.', 'success')
    } catch {
      showToast('Could not download PDF report.', 'error')
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-navy-900">Analysis History</h1>
          <p className="mt-0.5 text-sm text-navy-600">
            Persistent SQLite history scoped to your authenticated account ({total} total session(s)).
          </p>
        </div>
        <Link to="/upload" className="btn-primary text-xs">
          <Upload className="h-4 w-4" />
          New MRI Analysis
        </Link>
      </div>

      {/* Filters */}
      <div className="card p-4 grid grid-cols-1 gap-3 md:grid-cols-4">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-navy-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setPage(1)
              setSearch(e.target.value)
            }}
            placeholder="Search name or ID..."
            className="w-full rounded-xl border border-navy-200 py-2 pl-9 pr-3 text-sm focus:border-clinical-500 focus:outline-none"
          />
        </div>
        <select
          value={reviewStatus}
          onChange={(e) => {
            setPage(1)
            setReviewStatus(e.target.value)
          }}
          className="rounded-xl border border-navy-200 bg-white px-3 py-2 text-sm focus:border-clinical-500 focus:outline-none"
        >
          <option value="all">All Review Statuses</option>
          {DECISION_OPTIONS.map((opt) => (
            <option key={opt} value={opt}>{opt}</option>
          ))}
        </select>
        <input
          type="date"
          value={dateFrom}
          onChange={(e) => {
            setPage(1)
            setDateFrom(e.target.value)
          }}
          aria-label="From date"
          className="rounded-xl border border-navy-200 px-3 py-2 text-sm focus:border-clinical-500 focus:outline-none"
        />
        <input
          type="date"
          value={dateTo}
          onChange={(e) => {
            setPage(1)
            setDateTo(e.target.value)
          }}
          aria-label="To date"
          className="rounded-xl border border-navy-200 px-3 py-2 text-sm focus:border-clinical-500 focus:outline-none"
        />
      </div>

      {/* Table */}
      <div className="card overflow-hidden">
        {loading ? (
          <div className="flex h-48 items-center justify-center gap-2 text-sm text-navy-500">
            <Loader2 className="h-5 w-5 animate-spin text-clinical-600" />
            Loading history...
          </div>
        ) : items.length === 0 ? (
          <div className="p-12 text-center space-y-3">
            <History className="mx-auto h-10 w-10 text-navy-300" />
            <p className="text-sm font-semibold text-navy-900">No matching analysis sessions</p>
            <p className="text-xs text-navy-500">Try adjusting filters or start a new MRI batch analysis.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-navy-100 text-left text-xs">
              <thead className="bg-navy-50/70 font-semibold uppercase tracking-wide text-navy-500">
                <tr>
                  <th className="px-5 py-3">Session</th>
                  <th className="px-3 py-3">Date / Time</th>
                  <th className="px-3 py-3">Images</th>
                  <th className="px-3 py-3">Abnormal</th>
                  <th className="px-3 py-3">Uncertain</th>
                  <th className="px-3 py-3">Review Status</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-navy-100/70 bg-white">
                {items.map((s) => (
                  <tr key={s.id} className="hover:bg-clinical-50/30">
                    <td className="px-5 py-3">
                      <p className="font-semibold text-navy-900">{s.session_name}</p>
                      <p className="text-[10px] text-navy-500">ID: {s.id.slice(0, 8)} · {s.collection_type}</p>
                    </td>
                    <td className="px-3 py-3 text-navy-600">
                      {s.created_at ? new Date(s.created_at).toLocaleString() : '—'}
                    </td>
                    <td className="px-3 py-3 font-semibold text-navy-900">
                      {s.analyzed_count || s.total_images}
                    </td>
                    <td className="px-3 py-3 font-bold text-red-700">{s.abnormal_count || 0}</td>
                    <td className="px-3 py-3 font-bold text-amber-700">{s.uncertain_count || 0}</td>
                    <td className="px-3 py-3 font-medium text-navy-700">{s.review_status}</td>
                    <td className="px-5 py-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <Link
                          to={`/viewer/${s.id}`}
                          className="rounded-lg border border-clinical-200 bg-clinical-50 px-2.5 py-1.5 font-semibold text-clinical-700 hover:bg-clinical-100"
                        >
                          View Analysis
                        </Link>
                        <button
                          onClick={() => handlePdf(s.id)}
                          className="rounded-lg border border-navy-200 bg-white px-2 py-1.5 text-navy-700 hover:bg-navy-50"
                          title="Download PDF Report"
                          aria-label="Download PDF Report"
                        >
                          <FileDown className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => setConfirmDeleteId(s.id)}
                          className="rounded-lg border border-red-200 bg-white px-2 py-1.5 text-red-600 hover:bg-red-50"
                          title="Delete Analysis"
                          aria-label="Delete Analysis"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        {totalPages > 1 && (
          <div className="flex items-center justify-between border-t border-navy-100 px-5 py-3 text-xs">
            <span className="text-navy-500">
              Page {page} of {totalPages}
            </span>
            <div className="flex gap-2">
              <button
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
                className="btn-secondary py-1.5 px-2.5 text-xs"
              >
                <ChevronLeft className="h-3.5 w-3.5" /> Prev
              </button>
              <button
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="btn-secondary py-1.5 px-2.5 text-xs"
              >
                Next <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Confirm Delete Dialog */}
      {confirmDeleteId && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-navy-950/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="card max-w-sm w-full p-6 space-y-4">
            <h3 className="text-base font-bold text-navy-900">Delete Analysis Session?</h3>
            <p className="text-xs text-navy-600 leading-relaxed">
              This will permanently remove session <strong>{confirmDeleteId.slice(0, 8)}</strong>,
              its stored private MRI files, AI summaries, and simulated human reviews from SQLite.
            </p>
            <div className="flex justify-end gap-2">
              <button onClick={() => setConfirmDeleteId(null)} className="btn-secondary text-xs">
                Cancel
              </button>
              <button
                onClick={handleConfirmDelete}
                className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-700"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Delete Permanently
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
