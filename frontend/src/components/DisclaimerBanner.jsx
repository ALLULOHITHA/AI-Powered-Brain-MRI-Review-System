import { AlertTriangle } from 'lucide-react'

export default function DisclaimerBanner({ compact = false }) {
  if (compact) {
    return (
      <div
        role="note"
        className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/90 px-3.5 py-2.5 text-xs leading-relaxed text-amber-950"
      >
        <AlertTriangle
          className="mt-0.5 h-4 w-4 shrink-0 text-amber-600"
          strokeWidth={2}
          aria-hidden="true"
        />
        <p>
          <strong>Research Assistant Only:</strong> AI-generated outputs support simulated review
          and do not constitute a medical diagnosis. Independent radiologist verification is
          required. A <strong>Not Flagged</strong> status does not guarantee medical normality.
        </p>
      </div>
    )
  }

  return (
    <div
      role="note"
      className="no-print flex items-start gap-3.5 rounded-2xl border border-amber-200/90 bg-amber-50/95 px-4 py-3.5 text-sm text-amber-950 shadow-sm"
    >
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-amber-100 text-amber-700">
        <AlertTriangle className="h-5 w-5" strokeWidth={2} aria-hidden="true" />
      </div>
      <div className="min-w-0">
        <p className="font-semibold text-amber-950">
          AI-Assisted Research Prototype — Not a Clinical Diagnosis
        </p>
        <p className="mt-0.5 text-xs leading-relaxed text-amber-900/90">
          This hackathon decision-support application is trained exclusively on the public
          Mars-Shot-X 2D JPG dataset. It does <strong>not</strong> confirm disease or replace
          qualified radiologist interpretation. A <strong>Not Flagged</strong> prediction does not
          prove an MRI image is medically normal, and all human reviews recorded in this portal are
          simulated.
        </p>
      </div>
    </div>
  )
}
