import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  CheckCircle2,
  ClipboardCheck,
  FileDown,
  FileText,
  Loader2,
  Printer,
  RefreshCw,
  ScanLine,
  ShieldAlert,
  Sparkles,
  XCircle,
} from 'lucide-react'
import DisclaimerBanner from '../components/DisclaimerBanner'
import { useToast } from '../components/ToastContext'
import {
  downloadPdfReport,
  generateAnalysisSummary,
  getAnalysis,
  getAnalysisHistory,
} from '../services/api'

const JUDGE_CRITERIA = [
  { key: 'accuracy', label: 'Accuracy' },
  { key: 'completeness', label: 'Completeness' },
  { key: 'no_invented_findings', label: 'No Invented Findings' },
  { key: 'clarity', label: 'Clarity' },
  { key: 'cautious_wording', label: 'Cautious Wording' },
]

export default function SummaryPage() {
  const { analysisId } = useParams()
  const navigate = useNavigate()
  const { showToast } = useToast()

  const [analysis, setAnalysis] = useState(null)
  const [loading, setLoading] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')

    async function load() {
      let target = analysisId
      if (!target) {
        const hist = await getAnalysisHistory({ page: 1, page_size: 5 })
        const first = (hist.items || []).find((i) => i.status === 'analyzed') || hist.items?.[0]
        if (!first) {
          if (active) {
            setAnalysis(null)
            setLoading(false)
          }
          return
        }
        navigate(`/summary/${first.id}`, { replace: true })
        return
      }
      const data = await getAnalysis(target)
      if (active) setAnalysis(data)
    }

    load()
      .catch((err) => {
        if (active) setError(err?.response?.data?.detail || 'Failed to load summary.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [analysisId, navigate])

  async function handleGenerate(force = false) {
    if (!analysis) return
    setGenerating(true)
    setError('')
    try {
      const updated = await generateAnalysisSummary(analysis.id, force)
      setAnalysis(updated)
      showToast('AI review summary updated.', 'success')
    } catch (err) {
      setError(err?.response?.data?.detail || 'Failed to generate summary.')
    } finally {
      setGenerating(false)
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
        Loading AI review summary...
      </div>
    )
  }

  if (!analysis) {
    return (
      <div className="card p-12 text-center space-y-3">
        <FileText className="mx-auto h-10 w-10 text-navy-300" />
        <h2 className="text-lg font-bold text-navy-900">No Analyzed Session Found</h2>
        <p className="text-sm text-navy-500">
          Upload and analyze MRI images first to generate a structured review summary.
        </p>
        <Link to="/upload" className="btn-primary inline-flex">
          New MRI Analysis
        </Link>
      </div>
    )
  }

  const summary = analysis.latest_summary
  const judge = summary?.evaluation
  const detChecks = summary?.deterministic_checks || judge?.deterministic_checks
  const unitLabel = analysis.is_verified_series ? 'Slices Analyzed' : 'MRI Images Analyzed'

  return (
    <div className="space-y-6">
      <div className="no-print flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-navy-900">AI Review Summary</h1>
          <p className="mt-0.5 text-sm text-navy-500">
            <span className="font-semibold text-navy-800">{analysis.session_name}</span>
            {' · '}
            {analysis.collection_type}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to={`/viewer/${analysis.id}`} className="btn-secondary text-xs">
            <ScanLine className="h-3.5 w-3.5" />
            Image Viewer
          </Link>
          <Link to={`/reviews/${analysis.id}`} className="btn-secondary text-xs">
            <ClipboardCheck className="h-3.5 w-3.5" />
            Human Verification
          </Link>
          <button onClick={() => window.print()} className="btn-secondary text-xs">
            <Printer className="h-3.5 w-3.5" />
            Print
          </button>
          <button onClick={handlePdf} className="btn-secondary text-xs">
            <FileDown className="h-3.5 w-3.5" />
            Download PDF
          </button>
          <button
            onClick={() => handleGenerate(Boolean(summary))}
            disabled={generating || analysis.status !== 'analyzed'}
            className="btn-primary text-xs"
          >
            {generating ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : summary ? (
              <RefreshCw className="h-3.5 w-3.5" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            {summary ? 'Regenerate' : 'Generate Summary'}
          </button>
        </div>
      </div>

      <DisclaimerBanner />

      {error && (
        <div role="alert" className="rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Batch KPIs */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <div className="card p-4">
          <p className="text-[11px] font-semibold uppercase text-navy-500">{unitLabel}</p>
          <p className="mt-1 text-2xl font-bold text-navy-900">{analysis.analyzed_count}</p>
        </div>
        <div className="card p-4">
          <p className="text-[11px] font-semibold uppercase text-red-600">Potentially Abnormal</p>
          <p className="mt-1 text-2xl font-bold text-red-700">{analysis.abnormal_count}</p>
        </div>
        <div className="card p-4">
          <p className="text-[11px] font-semibold uppercase text-amber-600">Uncertain</p>
          <p className="mt-1 text-2xl font-bold text-amber-700">{analysis.uncertain_count}</p>
        </div>
        <div className="card p-4">
          <p className="text-[11px] font-semibold uppercase text-navy-700">Requires Human Review</p>
          <p className="mt-1 text-2xl font-bold text-clinical-700">
            {analysis.requires_human_review_count}
          </p>
        </div>
        <div className="card p-4">
          <p className="text-[11px] font-semibold uppercase text-emerald-700">Not Flagged</p>
          <p className="mt-1 text-2xl font-bold text-emerald-700">{analysis.not_flagged_count}</p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Markdown Summary */}
        <div className="lg:col-span-2 space-y-4">
          <div className="card print-full p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-navy-100 pb-4">
              <div className="flex items-center gap-2.5">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-clinical-50 text-clinical-700">
                  <Sparkles className="h-5 w-5" aria-hidden="true" />
                </div>
                <div>
                  <h2 className="text-base font-bold text-navy-900">Structured Review Draft</h2>
                  <p className="text-xs text-navy-500">
                    {summary
                      ? `Source: ${summary.summary_source === 'groq' ? 'Groq LLM' : 'Python Template Fallback'} · ${summary.llm_model_name}`
                      : 'Not generated yet'}
                  </p>
                </div>
              </div>
              <span className="rounded-full border border-clinical-200 bg-clinical-50 px-3 py-1 text-[11px] font-semibold text-clinical-800">
                No MRI Images Sent to LLM
              </span>
            </div>

            {!summary ? (
              <div className="py-10 text-center space-y-3">
                <p className="text-sm text-navy-600">
                  Generate a cautious, formatted Markdown review summary strictly from the model&apos;s
                  structured prediction metadata.
                </p>
                <button
                  onClick={() => handleGenerate(false)}
                  disabled={generating || analysis.status !== 'analyzed'}
                  className="btn-primary inline-flex"
                >
                  {generating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                  Generate AI Summary
                </button>
              </div>
            ) : (
              <div className="space-y-4">
                <article className="markdown-body rounded-2xl border border-navy-100 bg-white p-5 text-sm leading-relaxed text-navy-800">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>
                    {summary.generated_summary}
                  </ReactMarkdown>
                </article>
                <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
                  <span>{summary.disclaimer}</span>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Right Sidebar: Deterministic Checks + Separate Judge Card */}
        <div className="space-y-4">
          {detChecks?.checks && (
            <div className="card p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-navy-900">Deterministic Fidelity Checks</h3>
                <span className="rounded-lg bg-navy-50 px-2 py-0.5 text-xs font-bold text-navy-800">
                  {detChecks.passed_count}/{detChecks.total_checks}
                </span>
              </div>
              <ul className="space-y-1.5 text-xs">
                {Object.entries(detChecks.checks).map(([key, passed]) => (
                  <li key={key} className="flex items-center gap-2">
                    {passed ? (
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                    ) : (
                      <XCircle className="h-3.5 w-3.5 shrink-0 text-red-600" />
                    )}
                    <span className={passed ? 'text-navy-700' : 'text-red-700 font-medium'}>
                      {key.replaceAll('_', ' ')}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {judge && (
            <div className="card p-5 space-y-3">
              <div>
                <h3 className="text-sm font-bold text-navy-900">
                  LLM Summary Quality Scores
                </h3>
                <p className="text-[11px] text-navy-500">
                  Text fidelity &amp; safety only — <strong>not</strong> medical diagnostic accuracy.
                </p>
              </div>
              {judge.evaluated ? (
                <>
                  <div className="rounded-xl bg-clinical-50 border border-clinical-200 p-3 flex items-center justify-between">
                    <span className="text-xs font-semibold text-clinical-900">Average Score</span>
                    <span className="text-xl font-bold text-clinical-800">
                      {judge.average_score}/5
                    </span>
                  </div>
                  <div className="space-y-2 text-xs">
                    {JUDGE_CRITERIA.map(({ key, label }) => (
                      <div key={key} className="flex items-center justify-between">
                        <span className="text-navy-600">{label}</span>
                        <span className="font-bold text-navy-900">{judge[key] ?? '—'} / 5</span>
                      </div>
                    ))}
                  </div>
                  <p className="text-[11px] text-navy-500">
                    Judge model: <strong>{judge.evaluator_model}</strong>
                  </p>
                  {judge.feedback && (
                    <p className="rounded-xl bg-emerald-50 border border-emerald-200 p-3 text-xs text-emerald-900">
                      {judge.feedback}
                    </p>
                  )}
                </>
              ) : (
                <p className="text-xs text-navy-500">{judge.error || 'Judge evaluation skipped.'}</p>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
