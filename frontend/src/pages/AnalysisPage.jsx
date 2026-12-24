import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  Eye,
  FileDown,
  FileText,
  Layers,
  Loader2,
  Maximize2,
  Play,
  RotateCcw,
  SunMedium,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import DisclaimerBanner from '../components/DisclaimerBanner'
import StatusBadge from '../components/StatusBadge'
import { useToast } from '../components/ToastContext'
import { DECISION_OPTIONS } from './HumanVerificationPage'
import {
  analyzeBatch,
  downloadPdfReport,
  getAnalysis,
  getAnalysisHistory,
  getImageUrl,
  submitHumanReview,
} from '../services/api'

const FILTERS = [
  'All Images',
  'Potentially Abnormal',
  'Uncertain',
  'Not Flagged',
  'Requires Human Review',
  'Analysis Failed',
]

const STATUS_TINTS = {
  'Potentially Abnormal': 'border-red-200 bg-red-50/70 hover:bg-red-50',
  Uncertain: 'border-amber-200 bg-amber-50/70 hover:bg-amber-50',
  'Not Flagged': 'border-emerald-200 bg-emerald-50/60 hover:bg-emerald-50',
  'Analysis Failed': 'border-slate-300 bg-slate-100 hover:bg-slate-200/70',
  Pending: 'border-navy-100 bg-white hover:bg-navy-50/60',
}

export default function AnalysisPage() {
  const { analysisId, scanId } = useParams()
  const activeParamId = analysisId || scanId
  const navigate = useNavigate()
  const { showToast } = useToast()

  const [analysis, setAnalysis] = useState(null)
  const [loading, setLoading] = useState(true)
  const [analyzing, setAnalyzing] = useState(false)
  const [activeIndex, setActiveIndex] = useState(0)
  const [filter, setFilter] = useState('All Images')
  const [showGradcam, setShowGradcam] = useState(false)
  const [lightboxOpen, setLightboxOpen] = useState(false)

  // Display-only image controls (never alters inference input!)
  const [zoom, setZoom] = useState(1)
  const [brightness, setBrightness] = useState(100)
  const [contrast, setContrast] = useState(100)

  // Quick per-image review draft
  const [imgDecision, setImgDecision] = useState('Pending Review')
  const [imgNotes, setImgNotes] = useState('')
  const [savingReview, setSavingReview] = useState(false)

  useEffect(() => {
    let active = true
    setLoading(true)
    async function load() {
      let target = activeParamId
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
        navigate(`/viewer/${first.id}`, { replace: true })
        return
      }
      const data = await getAnalysis(target)
      if (!active) return
      setAnalysis(data)
      setActiveIndex(0)
    }
    load()
      .catch((err) => showToast(err?.response?.data?.detail || 'Failed to load analysis.', 'error'))
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [activeParamId, navigate, showToast])

  const images = analysis?.images || []
  const current = images[activeIndex] || null

  useEffect(() => {
    setImgDecision(current?.human_review?.decision || 'Pending Review')
    setImgNotes(current?.human_review?.notes || '')
  }, [current?.image_id, current?.human_review?.decision, current?.human_review?.notes])

  const filteredImages = useMemo(() => {
    if (filter === 'All Images') return images
    if (filter === 'Requires Human Review') return images.filter((i) => i.requires_human_review)
    return images.filter((i) => i.prediction_status === filter)
  }, [images, filter])

  const chartData = useMemo(() => {
    if (!analysis) return []
    return [
      { name: 'Potentially Abnormal', count: analysis.abnormal_count || 0, fill: '#e11d48' },
      { name: 'Uncertain', count: analysis.uncertain_count || 0, fill: '#d97706' },
      { name: 'Not Flagged', count: analysis.not_flagged_count || 0, fill: '#059669' },
      { name: 'Failed', count: analysis.failed_count || 0, fill: '#64748b' },
    ]
  }, [analysis])

  useEffect(() => {
    function onKey(e) {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return
      if (e.key === 'ArrowLeft') setActiveIndex((i) => Math.max(0, i - 1))
      if (e.key === 'ArrowRight') setActiveIndex((i) => Math.min(images.length - 1, i + 1))
      if (e.key === 'Escape') setLightboxOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [images.length])

  function resetDisplayControls() {
    setZoom(1)
    setBrightness(100)
    setContrast(100)
  }

  async function handleRunAnalysis() {
    if (!analysis) return
    setAnalyzing(true)
    try {
      const updated = await analyzeBatch(analysis.id)
      setAnalysis(updated)
      showToast(`Analyzed ${updated.analyzed_count} image(s).`, 'success')
    } catch (err) {
      showToast(err?.response?.data?.detail || 'Batch analysis failed.', 'error')
    } finally {
      setAnalyzing(false)
    }
  }

  async function handleSaveImageReview(e) {
    e.preventDefault()
    if (!analysis || !current) return
    setSavingReview(true)
    try {
      const updated = await submitHumanReview(analysis.id, {
        image_id: current.image_id,
        decision: imgDecision,
        notes: imgNotes,
      })
      setAnalysis(updated)
      showToast(`Saved simulated review for image #${current.image_number}.`, 'success')
    } catch (err) {
      showToast(err?.response?.data?.detail || 'Could not save review.', 'error')
    } finally {
      setSavingReview(false)
    }
  }

  async function handlePdf() {
    try {
      await downloadPdfReport(analysis.id)
      showToast('PDF report downloaded.', 'success')
    } catch {
      showToast('Could not download PDF report.', 'error')
    }
  }

  if (loading) {
    return (
      <div className="flex h-64 items-center justify-center gap-2 text-sm text-navy-600">
        <Loader2 className="h-5 w-5 animate-spin text-clinical-600" />
        Loading MRI image viewer...
      </div>
    )
  }

  if (!analysis) {
    return (
      <div className="card p-12 text-center space-y-3">
        <Layers className="mx-auto h-10 w-10 text-navy-300" />
        <h2 className="text-lg font-bold text-navy-900">No Analysis Session Selected</h2>
        <p className="text-sm text-navy-500">
          Upload one or more MRI images to launch the interactive viewer.
        </p>
        <Link to="/upload" className="btn-primary inline-flex">
          New MRI Analysis
        </Link>
      </div>
    )
  }

  const displayedUrl =
    showGradcam && current?.gradcam_url
      ? getImageUrl(current.gradcam_url)
      : getImageUrl(current?.image_url)

  const imgStyle = {
    transform: `scale(${zoom})`,
    filter: `brightness(${brightness}%) contrast(${contrast}%)`,
  }

  const unitWord = analysis.is_verified_series ? 'Slice' : 'Image'

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-navy-900">MRI Image Viewer &amp; Batch Overview</h1>
          <p className="mt-0.5 text-sm text-navy-500">
            <strong className="text-navy-800">{analysis.session_name}</strong> ·{' '}
            <span className="rounded bg-clinical-50 px-1.5 py-0.5 text-xs font-semibold text-clinical-800">
              {analysis.collection_type}
            </span>
            {analysis.processing_duration_seconds != null && (
              <span> · {analysis.processing_duration_seconds}s</span>
            )}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {analysis.status !== 'analyzed' && (
            <button onClick={handleRunAnalysis} disabled={analyzing} className="btn-primary text-xs">
              {analyzing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
              Run Batch Analysis
            </button>
          )}
          <Link to={`/summary/${analysis.id}`} className="btn-primary text-xs">
            <FileText className="h-3.5 w-3.5" />
            AI Summary
          </Link>
          <Link to={`/reviews/${analysis.id}`} className="btn-secondary text-xs">
            <ClipboardCheck className="h-3.5 w-3.5" />
            Verification Console
          </Link>
          <button onClick={handlePdf} className="btn-secondary text-xs">
            <FileDown className="h-3.5 w-3.5" />
            PDF
          </button>
        </div>
      </div>

      <DisclaimerBanner compact />

      {analysis.capability_note && (
        <div className="rounded-2xl border border-clinical-200 bg-clinical-50 px-4 py-2.5 text-xs text-clinical-900">
          <strong>Scope Note:</strong> {analysis.capability_note}
        </div>
      )}

      {analysis.warnings?.length > 0 && (
        <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
          <ul className="list-disc pl-4 space-y-0.5">
            {analysis.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Main Viewer Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Thumbnail Sidebar */}
        <div className="lg:col-span-3 card flex max-h-[760px] flex-col overflow-hidden">
          <div className="border-b border-navy-100 p-3.5 space-y-2.5">
            <p className="text-xs font-bold text-navy-900">
              Thumbnails ({filteredImages.length})
            </p>
            <div className="flex flex-wrap gap-1">
              {FILTERS.map((f) => (
                <button
                  key={f}
                  onClick={() => setFilter(f)}
                  className={`rounded-md px-2 py-0.5 text-[10px] font-semibold transition ${
                    filter === f
                      ? 'bg-clinical-600 text-white'
                      : 'bg-navy-50 text-navy-600 hover:bg-navy-100'
                  }`}
                >
                  {f}
                </button>
              ))}
            </div>
          </div>

          <div className="flex-1 overflow-y-auto p-2.5 space-y-1.5">
            {filteredImages.length === 0 ? (
              <p className="p-4 text-center text-xs text-navy-500">No images match filter.</p>
            ) : (
              filteredImages.map((im) => {
                const idx = images.findIndex((x) => x.image_id === im.image_id)
                const active = idx === activeIndex
                const tint = STATUS_TINTS[im.prediction_status] || STATUS_TINTS.Pending
                return (
                  <button
                    key={im.image_id}
                    onClick={() => setActiveIndex(idx)}
                    className={`w-full flex items-center gap-2.5 rounded-xl border p-2 text-left transition ${tint} ${
                      active ? 'ring-2 ring-clinical-500 shadow-xs' : ''
                    }`}
                  >
                    <img
                      src={getImageUrl(im.image_url)}
                      alt={im.original_filename}
                      className="h-11 w-11 shrink-0 rounded-lg bg-navy-950 object-cover"
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex justify-between gap-1 text-[11px] font-bold text-navy-900">
                        <span>{unitWord} {im.image_number}</span>
                        <span>
                          {im.confidence_score != null ? `${(im.confidence_score * 100).toFixed(0)}%` : '—'}
                        </span>
                      </div>
                      <p className="truncate text-[10px] text-navy-600">{im.predicted_class || im.original_filename}</p>
                      <div className="mt-0.5">
                        <StatusBadge status={im.prediction_status} size="sm" showIcon={false} />
                      </div>
                    </div>
                  </button>
                )
              })
            )}
          </div>
        </div>

        {/* Central Large MRI Display */}
        <div className="lg:col-span-9 space-y-4">
          <div className="card overflow-hidden">
            {/* Toolbar */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-navy-100 px-4 py-3 text-xs">
              <div className="flex items-center gap-2">
                <span className="font-bold text-navy-900">
                  {unitWord} {current?.image_number || 0} of {images.length}
                </span>
                {current?.ordering_note && (
                  <span className="hidden sm:inline rounded bg-navy-50 px-2 py-0.5 text-[10px] font-medium text-navy-600">
                    {current.ordering_note}
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.max(0.5, Number((z - 0.25).toFixed(2))))}
                  className="rounded-lg border border-navy-200 p-1.5 text-navy-700 hover:bg-navy-50"
                  title="Zoom out"
                  aria-label="Zoom out"
                >
                  <ZoomOut className="h-3.5 w-3.5" />
                </button>
                <span className="min-w-[40px] text-center font-semibold text-navy-700">
                  {Math.round(zoom * 100)}%
                </span>
                <button
                  type="button"
                  onClick={() => setZoom((z) => Math.min(3, Number((z + 0.25).toFixed(2))))}
                  className="rounded-lg border border-navy-200 p-1.5 text-navy-700 hover:bg-navy-50"
                  title="Zoom in"
                  aria-label="Zoom in"
                >
                  <ZoomIn className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={resetDisplayControls}
                  className="rounded-lg border border-navy-200 p-1.5 text-navy-700 hover:bg-navy-50"
                  title="Reset zoom & display adjustments"
                  aria-label="Reset zoom"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                </button>
                {current?.gradcam_url && (
                  <button
                    type="button"
                    onClick={() => setShowGradcam((v) => !v)}
                    className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 font-semibold transition ${
                      showGradcam
                        ? 'border-clinical-300 bg-clinical-100 text-clinical-800'
                        : 'border-navy-200 bg-white text-navy-700 hover:bg-navy-50'
                    }`}
                  >
                    <Eye className="h-3.5 w-3.5" />
                    {showGradcam ? 'Grad-CAM On' : 'Grad-CAM'}
                  </button>
                )}
                {current && (
                  <button
                    type="button"
                    onClick={() => setLightboxOpen(true)}
                    className="inline-flex items-center gap-1 rounded-lg border border-navy-200 px-2.5 py-1.5 font-medium text-navy-700 hover:bg-navy-50"
                  >
                    <Maximize2 className="h-3.5 w-3.5" />
                    Fullscreen
                  </button>
                )}
              </div>
            </div>

            {/* Image Stage */}
            <div className="relative flex min-h-[380px] max-h-[480px] items-center justify-center overflow-hidden bg-navy-950 p-4">
              {current ? (
                <img
                  src={displayedUrl}
                  alt={current.original_filename}
                  style={imgStyle}
                  onClick={() => setLightboxOpen(true)}
                  className="max-h-[440px] w-auto cursor-zoom-in rounded-lg object-contain transition-transform duration-150"
                />
              ) : (
                <p className="text-sm text-navy-300">No image available.</p>
              )}

              {current && (
                <div className="absolute left-4 top-4">
                  <StatusBadge status={current.prediction_status} />
                </div>
              )}

              {current && (
                <div className="absolute bottom-3 left-4 right-4 flex flex-wrap items-center justify-between gap-2 text-[11px] text-white/90">
                  <span className="rounded-lg bg-black/65 px-2.5 py-1 backdrop-blur-xs truncate max-w-[65%]">
                    {current.original_filename}
                  </span>
                  {showGradcam && (
                    <span className="rounded-lg bg-black/65 px-2.5 py-1 backdrop-blur-xs">
                      Grad-CAM attention only — not segmentation
                    </span>
                  )}
                </div>
              )}
            </div>

            {/* Navigation + Display Brightness/Contrast */}
            <div className="space-y-4 border-t border-navy-100 bg-white px-5 py-4">
              <div className="flex items-center gap-3">
                <button
                  onClick={() => setActiveIndex((i) => Math.max(0, i - 1))}
                  disabled={activeIndex <= 0}
                  className="btn-secondary px-3 py-2 text-xs"
                >
                  <ChevronLeft className="h-4 w-4" />
                  Previous
                </button>
                <input
                  type="range"
                  min={0}
                  max={Math.max(0, images.length - 1)}
                  value={activeIndex}
                  onChange={(e) => setActiveIndex(Number(e.target.value))}
                  className="flex-1 accent-clinical-600"
                  aria-label="Navigate images"
                />
                <button
                  onClick={() => setActiveIndex((i) => Math.min(images.length - 1, i + 1))}
                  disabled={activeIndex >= images.length - 1}
                  className="btn-secondary px-3 py-2 text-xs"
                >
                  Next
                  <ChevronRight className="h-4 w-4" />
                </button>
              </div>

              {/* Display-only sliders */}
              <div className="grid grid-cols-1 gap-3 rounded-xl border border-navy-100 bg-navy-50/40 px-4 py-2.5 text-xs sm:grid-cols-2">
                <label className="flex items-center gap-2.5 text-navy-600">
                  <SunMedium className="h-3.5 w-3.5 shrink-0 text-navy-500" />
                  <span className="w-20 font-medium">Brightness</span>
                  <input
                    type="range"
                    min={50}
                    max={180}
                    value={brightness}
                    onChange={(e) => setBrightness(Number(e.target.value))}
                    className="flex-1 accent-clinical-600"
                  />
                  <span className="w-9 text-right font-semibold">{brightness}%</span>
                </label>
                <label className="flex items-center gap-2.5 text-navy-600">
                  <span className="w-20 font-medium">Contrast</span>
                  <input
                    type="range"
                    min={50}
                    max={200}
                    value={contrast}
                    onChange={(e) => setContrast(Number(e.target.value))}
                    className="flex-1 accent-clinical-600"
                  />
                  <span className="w-9 text-right font-semibold">{contrast}%</span>
                </label>
              </div>

              {/* Prediction + Inline Review */}
              {current && (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  <div className="rounded-xl bg-navy-50/60 p-4 space-y-2">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-navy-500">
                      Original AI Prediction (Preserved)
                    </p>
                    <div className="flex items-center justify-between">
                      <p className="text-lg font-bold text-navy-900">
                        {current.predicted_class || 'Pending'}
                      </p>
                      <span className="text-sm font-bold text-clinical-700">
                        {current.confidence_score != null
                          ? `${(current.confidence_score * 100).toFixed(1)}%`
                          : '—'}
                      </span>
                    </div>
                    <p className="text-[10px] text-navy-500">
                      Uncalibrated softmax score — not a calibrated clinical probability.
                    </p>
                    {current.probabilities && Object.keys(current.probabilities).length > 0 && (
                      <div className="space-y-1 pt-2 border-t border-navy-200/70">
                        {Object.entries(current.probabilities).map(([cls, p]) => (
                          <div key={cls} className="flex items-center gap-2 text-[11px]">
                            <span className="w-24 truncate font-medium text-navy-700">{cls}</span>
                            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-navy-200/70">
                              <div
                                className="h-full rounded-full bg-clinical-600"
                                style={{ width: `${Math.round(p * 100)}%` }}
                              />
                            </div>
                            <span className="w-10 text-right font-semibold text-navy-800">
                              {(p * 100).toFixed(1)}%
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  <form onSubmit={handleSaveImageReview} className="rounded-xl border border-navy-100 bg-white p-4 space-y-2.5">
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-clinical-700">
                      Simulated Human Review — {unitWord} #{current.image_number}
                    </p>
                    <select
                      value={imgDecision}
                      onChange={(e) => setImgDecision(e.target.value)}
                      className="w-full rounded-lg border border-navy-200 bg-white px-2.5 py-2 text-xs focus:border-clinical-500 focus:outline-none"
                    >
                      {DECISION_OPTIONS.map((opt) => (
                        <option key={opt} value={opt}>{opt}</option>
                      ))}
                    </select>
                    <input
                      type="text"
                      value={imgNotes}
                      onChange={(e) => setImgNotes(e.target.value)}
                      placeholder="Optional reviewer note..."
                      className="w-full rounded-lg border border-navy-200 bg-white px-2.5 py-1.5 text-xs focus:border-clinical-500 focus:outline-none"
                    />
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] text-amber-800">Simulated only · Not clinical</span>
                      <button type="submit" disabled={savingReview} className="btn-primary py-1.5 px-3 text-xs">
                        {savingReview ? 'Saving…' : current.human_review ? 'Update Review' : 'Save Review'}
                      </button>
                    </div>
                  </form>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Batch Overview Section */}
      <section className="space-y-4">
        <h2 className="text-lg font-bold text-navy-900">Batch Analysis Overview</h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
          {[
            ['Uploaded', analysis.total_images, 'text-navy-900'],
            ['Analyzed', analysis.analyzed_count, 'text-clinical-700'],
            ['Potentially Abnormal', analysis.abnormal_count, 'text-red-700'],
            ['Uncertain', analysis.uncertain_count, 'text-amber-700'],
            ['Not Flagged', analysis.not_flagged_count, 'text-emerald-700'],
            ['Requires Review', analysis.requires_human_review_count, 'text-red-600'],
            ['Failed', analysis.failed_count, 'text-slate-600'],
          ].map(([label, val, color]) => (
            <div key={label} className="card p-3.5 text-center">
              <p className="text-[10px] font-semibold uppercase text-navy-500">{label}</p>
              <p className={`mt-1 text-2xl font-bold ${color}`}>{val ?? 0}</p>
            </div>
          ))}
        </div>

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
          <div className="lg:col-span-2 card p-5 space-y-3">
            <h3 className="text-sm font-bold text-navy-900">Prediction Distribution</h3>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 5, right: 8, left: -18, bottom: 25 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d9e2ec" />
                  <XAxis
                    dataKey="name"
                    tick={{ fontSize: 10, fill: '#486581' }}
                    angle={-15}
                    textAnchor="end"
                    interval={0}
                  />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#486581' }} />
                  <Tooltip />
                  <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                    {chartData.map((entry) => (
                      <Cell key={entry.name} fill={entry.fill} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="lg:col-span-3 card overflow-hidden">
            <div className="border-b border-navy-100 px-5 py-3.5">
              <h3 className="text-sm font-bold text-navy-900">Image-Level Results Table</h3>
            </div>
            <div className="max-h-72 overflow-auto">
              <table className="min-w-full divide-y divide-navy-100 text-left text-xs">
                <thead className="sticky top-0 bg-navy-50 font-semibold uppercase text-navy-500">
                  <tr>
                    <th className="px-4 py-2.5">#</th>
                    <th className="px-3 py-2.5">Filename</th>
                    <th className="px-3 py-2.5">Predicted Class</th>
                    <th className="px-3 py-2.5">Score*</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-3 py-2.5">Review</th>
                    <th className="px-4 py-2.5 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-100/70 bg-white">
                  {images.map((im, idx) => (
                    <tr key={im.image_id} className={idx === activeIndex ? 'bg-clinical-50/60' : ''}>
                      <td className="px-4 py-2 font-bold text-navy-900">{im.image_number}</td>
                      <td className="px-3 py-2 max-w-[150px] truncate text-navy-700">{im.original_filename}</td>
                      <td className="px-3 py-2 font-medium text-navy-900">{im.predicted_class || '—'}</td>
                      <td className="px-3 py-2 text-navy-700">
                        {im.confidence_score != null ? `${(im.confidence_score * 100).toFixed(1)}%` : '—'}
                      </td>
                      <td className="px-3 py-2">
                        <StatusBadge status={im.prediction_status} size="sm" showIcon={false} />
                      </td>
                      <td className="px-3 py-2 text-[11px] text-navy-600">
                        {im.human_review?.decision || 'Pending'}
                      </td>
                      <td className="px-4 py-2 text-right">
                        <button
                          onClick={() => {
                            setActiveIndex(idx)
                            window.scrollTo({ top: 0, behavior: 'smooth' })
                          }}
                          className="rounded-md bg-clinical-50 border border-clinical-200 px-2 py-1 text-[11px] font-semibold text-clinical-700 hover:bg-clinical-100"
                        >
                          View Image
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      {/* Fullscreen Lightbox */}
      {lightboxOpen && current && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-navy-950/95 p-4"
          onClick={() => setLightboxOpen(false)}
        >
          <div className="relative max-h-[94vh] max-w-5xl w-full space-y-3" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between text-white">
              <div className="flex items-center gap-3 text-sm">
                <span className="font-bold">{unitWord} {current.image_number} of {images.length}</span>
                <StatusBadge status={current.prediction_status} size="sm" />
                <span className="text-sky-200 text-xs">{current.original_filename}</span>
              </div>
              <button
                onClick={() => setLightboxOpen(false)}
                className="rounded-lg p-1.5 text-navy-200 hover:bg-white/10"
                aria-label="Close fullscreen"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <img
              src={displayedUrl}
              alt={current.original_filename}
              style={{ filter: `brightness(${brightness}%) contrast(${contrast}%)` }}
              className="mx-auto max-h-[82vh] w-auto rounded-xl object-contain"
            />
          </div>
        </div>
      )}
    </div>
  )
}
