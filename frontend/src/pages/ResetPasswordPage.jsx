import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { AlertCircle, ArrowLeft, Brain, CheckCircle2, Eye, EyeOff, Loader2 } from 'lucide-react'
import { useToast } from '../components/ToastContext'
import { authResetPassword, getErrorMessage } from '../services/api'
import { evaluatePasswordStrength } from './RegisterPage'

export default function ResetPasswordPage() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const { showToast } = useToast()
  const token = params.get('token') || ''

  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)

  const strength = evaluatePasswordStrength(newPassword)

  async function handleSubmit(e) {
    e.preventDefault()
    if (submitting) return
    setError('')

    if (!token) {
      setError('Missing password reset token. Please use the link from your reset message.')
      return
    }
    if (!strength.isStrong) {
      setError('Please meet all password strength requirements.')
      return
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }

    setSubmitting(true)
    try {
      const res = await authResetPassword({
        token,
        new_password: newPassword,
        confirm_password: confirmPassword,
      })
      setDone(true)
      showToast(res.message || 'Password reset successfully.', 'success')
      setTimeout(() => navigate('/login', { replace: true }), 1800)
    } catch (err) {
      setError(getErrorMessage(err, 'Invalid or expired reset link.'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-[#eef5fc] via-[#f6f9fd] to-[#e4effb] px-4 py-10">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center space-y-2">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-clinical-600 to-navy-800 text-white shadow-md">
            <Brain className="h-8 w-8" aria-hidden="true" />
          </div>
          <h1 className="text-2xl font-bold text-navy-900">Reset Password</h1>
          <p className="text-sm text-navy-600">
            Choose a new strong password for your account
          </p>
        </div>

        <form onSubmit={handleSubmit} className="card p-6 sm:p-8 space-y-4" noValidate>
          {!token && (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              <span>No reset token found in the URL. Please request a new reset link.</span>
            </div>
          )}

          {error && (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
              <span>{error}</span>
            </div>
          )}

          {done && (
            <div role="status" className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-900">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              <span>Password reset complete! Redirecting you to Sign In...</span>
            </div>
          )}

          <div>
            <label htmlFor="rp-pw" className="block text-xs font-semibold text-navy-700 mb-1">
              New Password
            </label>
            <div className="relative">
              <input
                id="rp-pw"
                type={showPw ? 'text' : 'password'}
                disabled={submitting || done}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Enter new strong password"
                className="w-full rounded-xl border border-navy-200 bg-white py-2.5 pl-3.5 pr-10 text-sm focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
              />
              <button
                type="button"
                onClick={() => setShowPw((v) => !v)}
                className="absolute right-3 top-2.5 text-navy-400 hover:text-navy-700"
                aria-label={showPw ? 'Hide password' : 'Show password'}
              >
                {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
            {newPassword && (
              <div className="mt-2 space-y-1.5">
                <div className="flex items-center gap-2">
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-navy-100">
                    <div
                      className={`h-full transition-all ${strength.barColor}`}
                      style={{ width: `${(strength.score / 4) * 100}%` }}
                    />
                  </div>
                  <span className="text-[11px] font-semibold text-navy-600">{strength.label}</span>
                </div>
                <div className="grid grid-cols-2 gap-1">
                  {strength.checks.map((c) => (
                    <div
                      key={c.label}
                      className={`flex items-center gap-1 text-[11px] ${
                        c.ok ? 'text-emerald-700 font-medium' : 'text-navy-400'
                      }`}
                    >
                      <CheckCircle2 className="h-3 w-3 shrink-0" />
                      <span>{c.label}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div>
            <label htmlFor="rp-cpw" className="block text-xs font-semibold text-navy-700 mb-1">
              Confirm New Password
            </label>
            <input
              id="rp-cpw"
              type={showPw ? 'text' : 'password'}
              disabled={submitting || done}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Re-enter new password"
              className="w-full rounded-xl border border-navy-200 bg-white px-3.5 py-2.5 text-sm focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
            />
          </div>

          <button type="submit" disabled={submitting || done || !token} className="btn-primary w-full py-3">
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {submitting ? 'Resetting...' : 'Reset Password'}
          </button>

          <Link
            to="/login"
            className="flex items-center justify-center gap-1.5 text-xs font-semibold text-clinical-700 hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Sign In
          </Link>
        </form>
      </div>
    </div>
  )
}
