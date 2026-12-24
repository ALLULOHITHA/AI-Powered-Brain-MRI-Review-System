import { useEffect, useState } from 'react'
import {
  BarChart3,
  CheckCircle2,
  Database,
  Info,
  Loader2,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import DisclaimerBanner from '../components/DisclaimerBanner'
import { getModelEvaluation } from '../services/api'

function pct(val) {
  if (val === null || val === undefined || Number.isNaN(val)) return '—'
  return `${(val * 100).toFixed(2)}%`
}

export default function EvaluationPage() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    getModelEvaluation()
      .then((res) => {
        if (active) setData(res)
      })
      .catch((err) => {
        if (active) setError(err?.response?.data?.detail || 'Failed to load evaluation metrics.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  if (loading) {
    return (
      <div className="flex h-64 items-center justify-center gap-2 text-sm text-navy-600">
        <Loader2 className="h-5 w-5 animate-spin text-clinical-600" />
        Loading evaluation metrics...
      </div>
    )
  }

  if (error || !data || !data.available) {
    return (
      <div className="card p-10 text-center space-y-2">
        <BarChart3 className="mx-auto h-10 w-10 text-navy-300" />
        <h2 className="text-base font-bold text-navy-900">Evaluation Results Not Available</h2>
        <p className="text-sm text-navy-500">{error || data?.message}</p>
      </div>
    )
  }

  const metrics = data.test_metrics || {}
  const cm = metrics.confusion_matrix || []
  const classes = data.classes || []
  const history = data.training_history || []
  const dsInfo = data.dataset_info || {}
  const overlap = data.overlap_verification || null
  const unc = data.uncertainty_analysis || null
  const llmEval = data.llm_judge_evaluation || null
  const maxCmVal = Math.max(1, ...cm.flatMap((row) => row.map((v) => Number(v) || 0)))

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-bold text-navy-900">Model &amp; Summary Evaluation</h1>
        <p className="mt-1 text-sm text-navy-600">
          MRI classification performance and LLM summary quality scores are reported{' '}
          <strong>separately</strong> — summary scores never measure diagnostic accuracy.
        </p>
      </div>

      <DisclaimerBanner compact />

      {/* SECTION A: MRI CLASSIFICATION MODEL METRICS */}
      <section className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-navy-200 pb-2">
          <h2 className="text-lg font-bold text-navy-900">
            A. MRI Image Classification Performance (Unseen Held-Out Test Set)
          </h2>
          <span className="rounded-full bg-clinical-50 border border-clinical-200 px-3 py-0.5 text-xs font-semibold text-clinical-800">
            {metrics.test_samples} Unseen Test Images
          </span>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            ['Accuracy', pct(metrics.accuracy), 'Includes ALL uncertain samples'],
            ['Precision', pct(metrics.precision), metrics.averaging || 'Weighted'],
            ['Recall (Sensitivity)', pct(metrics.recall), 'Weighted multi-class'],
            ['F1-Score', pct(metrics.f1_score), 'Harmonic mean of P & R'],
          ].map(([label, val, sub]) => (
            <div key={label} className="card p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-navy-500">{label}</p>
              <p className="mt-2 text-3xl font-bold text-clinical-700">{val}</p>
              <p className="mt-1 text-xs text-navy-500">{sub}</p>
            </div>
          ))}
        </div>

        {/* Uncertainty & Human Review Routing */}
        {unc && (
          <div className="card p-5 space-y-3 border-amber-200/80 bg-amber-50/40">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-navy-900">
                Uncertainty Handling (Threshold = {unc.uncertain_threshold})
              </h3>
              <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
                Uncertain samples NOT excluded from accuracy
              </span>
            </div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
              <div className="rounded-xl bg-white p-3 border border-navy-100">
                <p className="text-navy-500">Uncertain Test Predictions</p>
                <p className="mt-1 text-xl font-bold text-amber-700">
                  {unc.uncertain_count} <span className="text-xs font-medium">({unc.uncertain_pct}%)</span>
                </p>
              </div>
              <div className="rounded-xl bg-white p-3 border border-navy-100">
                <p className="text-navy-500">Requires Human Review</p>
                <p className="mt-1 text-xl font-bold text-red-700">
                  {unc.requires_human_review_count}{' '}
                  <span className="text-xs font-medium">({unc.requires_human_review_pct}%)</span>
                </p>
              </div>
              <div className="rounded-xl bg-white p-3 border border-navy-100">
                <p className="text-navy-500">Accuracy (All Samples)</p>
                <p className="mt-1 text-xl font-bold text-navy-900">
                  {pct(unc.accuracy_including_uncertain)}
                </p>
              </div>
              <div className="rounded-xl bg-white p-3 border border-navy-100">
                <p className="text-navy-500">Certain Subset Only (n={unc.certain_subset_count})</p>
                <p className="mt-1 text-xl font-bold text-clinical-700">
                  {pct(unc.certain_subset_accuracy_info_only)}
                </p>
              </div>
            </div>
            <p className="text-xs text-navy-600">{unc.threshold_methodology}</p>
          </div>
        )}

        {/* Binary Flagging + FP/FN */}
        {metrics.binary_flagging_metrics && (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div className="card p-4">
              <p className="text-[11px] font-semibold uppercase text-navy-500">
                Binary Flagging View (non-notumor vs notumor)
              </p>
              <p className="mt-1 text-sm font-bold text-navy-900">
                Acc {pct(metrics.binary_flagging_metrics.accuracy)} · P{' '}
                {pct(metrics.binary_flagging_metrics.precision)} · R{' '}
                {pct(metrics.binary_flagging_metrics.recall)} · F1{' '}
                {pct(metrics.binary_flagging_metrics.f1_score)}
              </p>
            </div>
            <div className="card flex items-center justify-between p-4">
              <div>
                <p className="text-xs font-semibold uppercase text-amber-700">False Positives (FP)</p>
                <p className="text-[11px] text-navy-500">notumor flagged as tumor</p>
              </div>
              <p className="text-3xl font-bold text-amber-600">{metrics.false_positives}</p>
            </div>
            <div className="card flex items-center justify-between p-4">
              <div>
                <p className="text-xs font-semibold uppercase text-red-700">False Negatives (FN)</p>
                <p className="text-[11px] text-navy-500">tumor predicted as notumor</p>
              </div>
              <p className="text-3xl font-bold text-red-600">{metrics.false_negatives}</p>
            </div>
          </div>
        )}

        {/* Loss Chart & Confusion Matrix */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="card p-6 space-y-3">
            <h3 className="text-base font-bold text-navy-900">Training &amp; Validation Loss</h3>
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={history} margin={{ top: 5, right: 16, left: -10, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#d9e2ec" />
                  <XAxis dataKey="epoch" tick={{ fontSize: 12, fill: '#486581' }} />
                  <YAxis tick={{ fontSize: 12, fill: '#486581' }} />
                  <Tooltip />
                  <Legend />
                  <Line type="monotone" dataKey="train_loss" name="Train Loss" stroke="#0272c4" strokeWidth={2.5} dot={{ r: 3 }} />
                  <Line type="monotone" dataKey="val_loss" name="Val Loss" stroke="#e11d48" strokeWidth={2.5} dot={{ r: 3 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="card p-6 space-y-3">
            <h3 className="text-base font-bold text-navy-900">Confusion Matrix (Test Set)</h3>
            <div className="overflow-x-auto">
              <table className="w-full border-separate border-spacing-2 text-center text-xs">
                <thead>
                  <tr>
                    <th className="p-2 text-left text-[10px] uppercase text-navy-400">Actual \ Pred</th>
                    {classes.map((cls) => (
                      <th key={cls} className="p-2 font-semibold text-navy-700">{cls}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {cm.map((row, rIdx) => (
                    <tr key={classes[rIdx]}>
                      <th className="p-2 text-left font-semibold text-navy-700">{classes[rIdx]}</th>
                      {row.map((val, cIdx) => {
                        const intensity = Math.max(0.08, val / maxCmVal)
                        const isDiag = rIdx === cIdx
                        return (
                          <td
                            key={cIdx}
                            className="rounded-xl p-3 font-bold"
                            style={{
                              backgroundColor: isDiag
                                ? `rgba(2, 114, 196, ${Math.min(0.88, intensity)})`
                                : `rgba(225, 29, 72, ${val === 0 ? 0.04 : Math.min(0.7, intensity)})`,
                              color: intensity > 0.45 && (isDiag || val > 0) ? '#fff' : '#0f2544',
                            }}
                          >
                            <div className="text-lg">{val}</div>
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {/* Dataset Split & Overlap Verification */}
        <div className="card p-6 space-y-4">
          <div className="flex items-center gap-2">
            <Database className="h-5 w-5 text-clinical-700" />
            <h3 className="text-base font-bold text-navy-900">Dataset &amp; Leakage Verification</h3>
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
            <div className="rounded-xl bg-navy-50/70 p-3">
              <p className="text-navy-500">Train / Val / Test</p>
              <p className="mt-1 font-bold text-navy-900">
                {dsInfo.train_count} / {dsInfo.val_count} / {dsInfo.test_count}
              </p>
            </div>
            <div className="rounded-xl bg-navy-50/70 p-3">
              <p className="text-navy-500">Duplicates Removed</p>
              <p className="mt-1 font-bold text-navy-900">{dsInfo.duplicates_removed}</p>
            </div>
            <div className="rounded-xl bg-navy-50/70 p-3">
              <p className="text-navy-500">Split Overlap (SHA-256)</p>
              <p className="mt-1 font-bold text-emerald-700 inline-flex items-center gap-1">
                {overlap?.verified_no_exact_duplicates ? (
                  <>
                    <CheckCircle2 className="h-3.5 w-3.5" /> 0 overlaps
                  </>
                ) : (
                  'Check report'
                )}
              </p>
            </div>
            <div className="rounded-xl bg-navy-50/70 p-3">
              <p className="text-navy-500">Patient IDs Available</p>
              <p className="mt-1 font-bold text-amber-700">No (disclosed)</p>
            </div>
          </div>
          <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50/80 p-3 text-xs text-amber-900">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <span>{dsInfo.split_note}</span>
          </div>
        </div>
      </section>

      {/* SECTION B: SEPARATE LLM SUMMARY QUALITY EVALUATION */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-navy-200 pb-2">
          <h2 className="text-lg font-bold text-navy-900 flex items-center gap-2">
            <Sparkles className="h-5 w-5 text-clinical-700" />
            B. LLM Summary Quality Evaluation (Text Fidelity &amp; Safety Only)
          </h2>
          <span className="rounded-full bg-amber-50 border border-amber-200 px-3 py-0.5 text-xs font-semibold text-amber-900">
            NOT a Medical Diagnostic Accuracy Metric
          </span>
        </div>

        {llmEval && llmEval.evaluated_count > 0 ? (
          <div className="space-y-4">
            <div className="card p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-navy-600">
                <span>
                  Generator: <strong>{llmEval.generator_model}</strong> · Independent Judge:{' '}
                  <strong>{llmEval.evaluator_model}</strong>
                </span>
                <span className="inline-flex items-center gap-1 font-semibold text-emerald-700">
                  <ShieldCheck className="h-4 w-4" />
                  Deterministic checks: {llmEval.deterministic_all_passed_count}/{llmEval.total_cases} passed
                </span>
              </div>

              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6 text-xs">
                {[
                  ['Accuracy', llmEval.mean_scores?.accuracy],
                  ['Completeness', llmEval.mean_scores?.completeness],
                  ['No Invented Findings', llmEval.mean_scores?.no_invented_findings],
                  ['Clarity', llmEval.mean_scores?.clarity],
                  ['Cautious Wording', llmEval.mean_scores?.cautious_wording],
                  ['Overall Mean', llmEval.overall_mean],
                ].map(([label, val]) => (
                  <div key={label} className="rounded-xl border border-navy-100 bg-navy-50/60 p-3 text-center">
                    <p className="text-navy-500 font-medium">{label}</p>
                    <p className="mt-1 text-xl font-bold text-navy-900">{val} / 5</p>
                  </div>
                ))}
              </div>

              <p className="text-xs text-navy-500 leading-relaxed">{llmEval.methodology}</p>
            </div>

            {llmEval.cases?.length > 0 && (
              <div className="card overflow-hidden">
                <div className="border-b border-navy-100 px-5 py-3">
                  <h3 className="text-sm font-bold text-navy-900">
                    Individual Unseen Test Summary Evaluations ({llmEval.cases.length} cases)
                  </h3>
                </div>
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-navy-100 text-left text-xs">
                    <thead className="bg-navy-50 font-semibold uppercase text-navy-500">
                      <tr>
                        <th className="px-4 py-2.5">Case</th>
                        <th className="px-3 py-2.5">Images</th>
                        <th className="px-3 py-2.5">Det. Checks</th>
                        <th className="px-3 py-2.5">Judge Avg</th>
                        <th className="px-4 py-2.5">Feedback</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-navy-100/70 bg-white">
                      {llmEval.cases.map((c) => (
                        <tr key={c.case_id}>
                          <td className="px-4 py-2.5 font-semibold text-navy-900">{c.session_name}</td>
                          <td className="px-3 py-2.5">{c.image_count}</td>
                          <td className="px-3 py-2.5 font-semibold text-emerald-700">
                            {c.deterministic_checks?.passed_count}/{c.deterministic_checks?.total_checks}
                          </td>
                          <td className="px-3 py-2.5 font-bold text-clinical-700">
                            {c.evaluation?.average_score ?? '—'} / 5
                          </td>
                          <td className="px-4 py-2.5 text-navy-600">{c.evaluation?.feedback || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="card p-6 text-sm text-navy-500">
            Run <code>python backend/evaluation/evaluate_summaries.py</code> to generate multi-case
            LLM summary evaluation scores.
          </div>
        )}
      </section>
    </div>
  )
}
