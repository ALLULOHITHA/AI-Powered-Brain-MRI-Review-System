import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertCircle, ArrowLeft, Brain, CheckCircle2, Loader2, Mail, Trash2 } from 'lucide-react'
import {
  authClearDevOutbox,
  authForgotPassword,
  authGetDevOutbox,
  getErrorMessage,
} from '../services/api'

export default function ForgotPasswordPage() {
  const [identifier, setIdentifier] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [successMsg, setSuccessMsg] = useState('')
  const [devOutboxAvailable, setDevOutboxAvailable] = useState(false)
  const [outboxMessages, setOutboxMessages] = useState([])
  const [loadingOutbox, setLoadingOutbox] = useState(false)

  async function handleSubmit(e) {
    e.preventDefault()
    if (submitting) return
    setError('')
    setSuccessMsg('')
    if (!identifier.trim()) {
      setError('Please enter your registered email address or username.')
      return
    }
    setSubmitting(true)
    try {
      const res = await authForgotPassword(identifier.trim())
      setSuccessMsg(res.message)
      setDevOutboxAvailable(Boolean(res.dev_outbox_available))
    } catch (err) {
      setError(getErrorMessage(err, 'Unable to process password reset request.'))
    } finally {
      setSubmitting(false)
    }
  }

  async function loadDevOutbox() {
    setLoadingOutbox(true)
    try {
      const res = await authGetDevOutbox()
      setOutboxMessages(res.messages || [])
    } catch {
      setOutboxMessages([])
    } finally {
      setLoadingOutbox(false)
    }
  }

  async function clearOutbox() {
    await authClearDevOutbox()
    setOutboxMessages([])
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-[#eef5fc] via-[#f6f9fd] to-[#e4effb] px-4 py-10">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center space-y-2">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-clinical-600 to-navy-800 text-white shadow-md">
            <Brain className="h-8 w-8" aria-hidden="true" />
          </div>
          <h1 className="text-2xl font-bold text-navy-900">Forgot Password</h1>
          <p className="text-sm text-navy-600">
            Request a single-use password reset link (15-minute expiry)
          </p>
        </div>

        <form onSubmit={handleSubmit} className="card p-6 sm:p-8 space-y-4" noValidate>
          {error && (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
              <span>{error}</span>
            </div>
          )}

          {successMsg && (
            <div role="status" className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-900">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              <span>{successMsg}</span>
            </div>
          )}

          <div>
            <label htmlFor="fp-id" className="block text-xs font-semibold text-navy-700 mb-1">
              Registered Email Address or Username
            </label>
            <div className="relative">
              <Mail className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-navy-400" />
              <input
                id="fp-id"
                type="text"
                disabled={submitting}
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="Enter your email or username"
                className="w-full rounded-xl border border-navy-200 bg-white py-2.5 pl-9 pr-3 text-sm text-navy-900 focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
              />
            </div>
          </div>

          <button type="submit" disabled={submitting} className="btn-primary w-full py-3">
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {submitting ? 'Submitting...' : 'Request Password Reset'}
          </button>

          <Link
            to="/login"
            className="flex items-center justify-center gap-1.5 text-xs font-semibold text-clinical-700 hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Sign In
          </Link>
        </form>

        {/* Development-only local email outbox viewer (disabled in production on backend) */}
        {devOutboxAvailable && (
          <div className="card p-4 space-y-3 border-amber-200 bg-amber-50/60">
            <div className="flex items-center justify-between gap-2">
              <div>
                <p className="text-xs font-bold text-amber-950">Local Dev Email Outbox</p>
                <p className="text-[10px] text-amber-800">
                  Simulated emails only (disabled in production; no real emails sent).
                </p>
              </div>
              <div className="flex gap-1.5">
                <button
                  type="button"
                  onClick={loadDevOutbox}
                  disabled={loadingOutbox}
                  className="rounded-lg border border-amber-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-amber-900 hover:bg-amber-100"
                >
                  {loadingOutbox ? 'Loading…' : 'Open Outbox'}
                </button>
                {outboxMessages.length > 0 && (
                  <button
                    type="button"
                    onClick={clearOutbox}
                    className="rounded-lg border border-amber-300 bg-white p-1 text-amber-800 hover:bg-red-50 hover:text-red-700"
                    title="Clear dev outbox"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </div>

            {outboxMessages.length > 0 && (
              <div className="space-y-2 max-h-60 overflow-y-auto">
                {outboxMessages.map((m) => (
                  <div key={m.id} className="rounded-xl border border-amber-200 bg-white p-3 text-xs space-y-1.5">
                    <p className="font-semibold text-navy-900">To: {m.to}</p>
                    <p className="text-[10px] text-navy-500">
                      {new Date(m.created_at).toLocaleString()} · Expires in {m.expires_minutes} min
                    </p>
                    <a
                      href={m.reset_url}
                      className="inline-block rounded-lg bg-clinical-600 px-3 py-1 text-[11px] font-semibold text-white hover:bg-clinical-700"
                    >
                      Open Simulated Reset Link
                    </a>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
