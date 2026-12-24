import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ClipboardCheck, Loader2, Save, ScanLine, ShieldAlert } from 'lucide-react'
import StatusBadge from '../components/StatusBadge'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../components/ToastContext'
import { getAnalysis, getAnalysisHistory, getImageUrl, submitHumanReview } from '../services/api'

export const DECISION_OPTIONS = [
  'Pending Review',
  'Agree — Needs Further Review',
  'Agree — Appears Unremarkable',
  'Disagree — Potential False Positive',
  'Disagree — Potential Missed Abnormality',
  'Inconclusive — Requires Expert Review',
  'Recommend Follow-Up Imaging',
]

export default function HumanVerificationPage() {
  const { analysisId } = useParams()
  const navigate = useNavigate()
  const { user } = useAuth()
  const { showToast } = useToast()

  const [analysis, setAnalysis] = useState(null)
  const [loading, setLoading] = useState(true)
  const [overallDecision, setOverallDecision] = useState('Pending Review')
  const [overallNotes, setOverallNotes] = useState('')
  const [savingOverall, setSavingOverall] = useState(false)

  // Per-image drafts keyed by image_id
  const [imgDrafts, setImgDrafts] = useState({})
  const [savingImgId, setSavingImgId] = useState('')

  useEffect(() => {
    let active = true
    setLoading(true)
    async function load() {
      let target = analysisId
      if (!target) {
        const hist = await getAnalysisHistory({ page: 1, page_size: 5 })
        const first = hist.items?.[0]
        if (!first) {
          if (active) {
            setAnalysis(null)
            setLoading(false)
          }
          return
        }
        navigate(`/reviews/${first.id}`, { replace: true })
        return
      }
      const data = await getAnalysis(target)
      if (!active) return
      setAnalysis(data)
      setOverallDecision(data.overall_review?.decision || 'Pending Review')
      setOverallNotes(data.overall_review?.notes || '')
      const drafts = {}
      for (const im of data.images || []) {
        drafts[im.image_id] = {
          decision: im.human_review?.decision || 'Pending Review',
          notes: im.human_review?.notes || '',
        }
      }
      setImgDrafts(drafts)
    }
    load()
      .catch(() => showToast('Failed to load verification session.', 'error'))
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [analysisId, navigate, showToast])

  async function saveOverall(e) {
    e.preventDefault()
    if (!analysis) return
    setSavingOverall(true)
    try {
      const updated = await submitHumanReview(analysis.id, {
        decision: overallDecision,
        notes: overallNotes,
      })
      setAnalysis(updated)
      showToast('Overall simulated review saved (AI predictions preserved).', 'success')
    } catch (err) {
      showToast(err?.response?.data?.detail || 'Could not save review.', 'error')
    } finally {
      setSavingOverall(false)
    }
  }

  async function saveImageReview(imageId) {
    const draft = imgDrafts[imageId]
    if (!analysis || !draft) return
    setSavingImgId(imageId)
    try {
      const updated = await submitHumanReview(analysis.id, {
        image_id: imageId,
        decision: draft.decision,
        notes: draft.notes,
      })
      setAnalysis(updated)
      showToast('Image review saved separately from AI output.', 'success')
    } catch (err) {
      showToast(err?.response?.data?.detail || 'Could not save image review.', 'error')
    } finally {
      setSavingImgId('')
    }
  }

  if (loading) {
    return (
      <div className="flex h-64 items-center justify-center gap-2 text-sm text-navy-600">
        <Loader2 className="h-5 w-5 animate-spin text-clinical-600" />
        Loading human verification console...
      </div>
    )
  }

  if (!analysis) {
    return (
      <div className="card p-12 text-center space-y-3">
        <ClipboardCheck className="mx-auto h-10 w-10 text-navy-300" />
        <h2 className="text-lg font-bold text-navy-900">No Sessions Available for Review</h2>
        <Link to="/upload" className="btn-primary inline-flex">New MRI Analysis</Link>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-navy-900">Human Verification</h1>
          <p className="mt-0.5 text-sm text-navy-500">
            Session: <strong className="text-navy-800">{analysis.session_name}</strong> · Reviewer:{' '}
            <strong className="text-clinical-700">{user?.full_name || user?.username}</strong>{' '}
            <span>(@{user?.username}{user?.email ? ` · ${user.email}` : ''})</span>
          </p>
        </div>
        <Link to={`/viewer/${analysis.id}`} className="btn-secondary text-xs">
          <ScanLine className="h-3.5 w-3.5" />
          Open Image Viewer
        </Link>
      </div>

      <div className="flex items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs font-medium text-amber-950">
        <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
        <span>
          <strong>Simulated human review for hackathon demonstration. Not a clinical diagnosis.</strong>{' '}
          Original AI model predictions are permanently preserved separately and never overwritten
          when you accept, disagree with, or override a prediction.
        </span>
      </div>

      {/* Overall Session Review */}
      <form onSubmit={saveOverall} className="card p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-bold text-navy-900">Overall Analysis-Session Review</h2>
          {analysis.overall_review?.updated_at && (
            <span className="text-xs text-navy-500">
              Last updated: {new Date(analysis.overall_review.updated_at).toLocaleString()}
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <div>
            <label className="block text-xs font-semibold text-navy-700 mb-1">
              Session Decision
            </label>
            <select
              value={overallDecision}
              onChange={(e) => setOverallDecision(e.target.value)}
              className="w-full rounded-xl border border-navy-200 bg-white px-3 py-2.5 text-sm focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
            >
              {DECISION_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>{opt}</option>
              ))}
            </select>
          </div>
          <div className="md:col-span-2">
            <label className="block text-xs font-semibold text-navy-700 mb-1">
              Review Notes
            </label>
            <input
              type="text"
              value={overallNotes}
              onChange={(e) => setOverallNotes(e.target.value)}
              placeholder="Document simulated review rationale or override reasoning..."
              className="w-full rounded-xl border border-navy-200 bg-white px-3.5 py-2.5 text-sm focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
            />
          </div>
        </div>

        <div className="flex justify-end">
          <button type="submit" disabled={savingOverall} className="btn-primary text-xs">
            {savingOverall ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
            {analysis.overall_review ? 'Update Session Review' : 'Save Session Review'}
          </button>
        </div>
      </form>

      {/* Per-Image AI vs Human Table */}
      <div className="card overflow-hidden">
        <div className="border-b border-navy-100 px-6 py-4">
          <h2 className="text-base font-bold text-navy-900">
            Individual Image Reviews (AI Prediction Preserved Separately)
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-navy-100 text-left text-xs">
            <thead className="bg-navy-50/60 font-semibold uppercase tracking-wide text-navy-500">
              <tr>
                <th className="px-4 py-3">Image</th>
                <th className="px-4 py-3">Original AI Prediction</th>
                <th className="px-4 py-3">Simulated Human Decision</th>
                <th className="px-4 py-3">Notes</th>
                <th className="px-4 py-3 text-right">Save</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-navy-100/70 bg-white">
              {(analysis.images || []).map((im) => {
                const draft = imgDrafts[im.image_id] || { decision: 'Pending Review', notes: '' }
                return (
                  <tr key={im.image_id}>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2.5">
                        <img
                          src={getImageUrl(im.image_url)}
                          alt={im.original_filename}
                          className="h-11 w-11 rounded-lg bg-navy-950 object-cover shrink-0"
                        />
                        <div className="min-w-0">
                          <p className="font-bold text-navy-900">#{im.image_number}</p>
                          <p className="truncate max-w-[140px] text-navy-500">{im.original_filename}</p>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3 space-y-1">
                      <p className="font-semibold text-navy-900">
                        {im.predicted_class || '—'}{' '}
                        {im.confidence_score != null ? `(${(im.confidence_score * 100).toFixed(1)}%)` : ''}
                      </p>
                      <StatusBadge status={im.prediction_status} size="sm" />
                    </td>
                    <td className="px-4 py-3">
                      <select
                        value={draft.decision}
                        onChange={(e) =>
                          setImgDrafts((prev) => ({
                            ...prev,
                            [im.image_id]: { ...draft, decision: e.target.value },
                          }))
                        }
                        className="w-56 rounded-lg border border-navy-200 bg-white px-2.5 py-1.5 text-xs focus:border-clinical-500 focus:outline-none"
                      >
                        {DECISION_OPTIONS.map((opt) => (
                          <option key={opt} value={opt}>{opt}</option>
                        ))}
                      </select>
                      {im.human_review?.updated_at && (
                        <p className="mt-1 text-[10px] text-navy-400">
                          Saved {new Date(im.human_review.updated_at).toLocaleString()}
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <input
                        type="text"
                        value={draft.notes}
                        onChange={(e) =>
                          setImgDrafts((prev) => ({
                            ...prev,
                            [im.image_id]: { ...draft, notes: e.target.value },
                          }))
                        }
                        placeholder="Optional note..."
                        className="w-48 rounded-lg border border-navy-200 bg-white px-2.5 py-1.5 text-xs focus:border-clinical-500 focus:outline-none"
                      />
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        disabled={savingImgId === im.image_id}
                        onClick={() => saveImageReview(im.image_id)}
                        className="btn-primary py-1.5 px-3 text-xs"
                      >
                        {savingImgId === im.image_id ? 'Saving…' : im.human_review ? 'Update' : 'Save'}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
