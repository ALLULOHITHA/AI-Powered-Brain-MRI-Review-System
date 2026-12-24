import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AlertCircle, Brain, CheckCircle2, Eye, EyeOff, Loader2 } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../components/ToastContext'
import { getErrorMessage } from '../services/api'

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/
const USERNAME_RE = /^[a-zA-Z0-9._-]{3,50}$/

export function evaluatePasswordStrength(pw) {
  const checks = [
    { label: 'At least 8 characters', ok: pw.length >= 8 },
    { label: 'Uppercase letter', ok: /[A-Z]/.test(pw) },
    { label: 'Lowercase letter', ok: /[a-z]/.test(pw) },
    { label: 'Number', ok: /\d/.test(pw) },
  ]
  const score = checks.filter((c) => c.ok).length
  const label = score <= 1 ? 'Weak' : score === 2 ? 'Fair' : score === 3 ? 'Good' : 'Strong'
  const barColor =
    score <= 1 ? 'bg-red-500' : score === 2 ? 'bg-amber-500' : score === 3 ? 'bg-sky-500' : 'bg-emerald-500'
  return { checks, score, label, barColor, isStrong: score === 4 }
}

export default function RegisterPage() {
  const { register } = useAuth()
  const { showToast } = useToast()
  const navigate = useNavigate()

  const [fullName, setFullName] = useState('')
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const strength = evaluatePasswordStrength(password)

  async function handleSubmit(e) {
    e.preventDefault()
    if (submitting) return
    setError('')

    const cleanName = fullName.trim()
    const cleanUser = username.trim().toLowerCase()
    const cleanEmail = email.trim().toLowerCase()

    if (cleanName.length < 2) {
      setError('Please enter your full name (at least 2 characters).')
      return
    }
    if (!USERNAME_RE.test(cleanUser)) {
      setError('Username must be 3–50 characters using letters, numbers, ".", "_", or "-".')
      return
    }
    if (!EMAIL_RE.test(cleanEmail)) {
      setError('Please enter a valid email address.')
      return
    }
    if (!strength.isStrong) {
      setError('Please satisfy all password strength requirements.')
      return
    }
    if (password !== confirmPassword) {
      setError('Password and confirm password do not match.')
      return
    }

    setSubmitting(true)
    try {
      const res = await register({
        full_name: cleanName,
        username: cleanUser,
        email: cleanEmail,
        password,
        confirm_password: confirmPassword,
      })
      showToast(`Welcome, ${res.user.full_name}! Account created.`, 'success')
      navigate('/', { replace: true })
    } catch (err) {
      setError(getErrorMessage(err, 'Registration failed. Please check your details.'))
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
          <h1 className="text-2xl font-bold text-navy-900">Create Account</h1>
          <p className="text-sm text-navy-600">
            Use fictional account details for hackathon evaluation
          </p>
        </div>

        <form onSubmit={handleSubmit} className="card p-6 sm:p-8 space-y-4" noValidate>
          {error && (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}

          <div>
            <label htmlFor="reg-fullname" className="block text-xs font-semibold text-navy-700 mb-1">
              Full Name
            </label>
            <input
              id="reg-fullname"
              type="text"
              autoComplete="name"
              disabled={submitting}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="e.g., Alex Morgan"
              className="w-full rounded-xl border border-navy-200 bg-white px-3.5 py-2.5 text-sm text-navy-900 focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
            />
          </div>

          <div>
            <label htmlFor="reg-username" className="block text-xs font-semibold text-navy-700 mb-1">
              Username
            </label>
            <input
              id="reg-username"
              type="text"
              autoComplete="username"
              disabled={submitting}
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="e.g., alex_morgan"
              className="w-full rounded-xl border border-navy-200 bg-white px-3.5 py-2.5 text-sm text-navy-900 focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
            />
          </div>

          <div>
            <label htmlFor="reg-email" className="block text-xs font-semibold text-navy-700 mb-1">
              Email Address
            </label>
            <input
              id="reg-email"
              type="email"
              autoComplete="email"
              disabled={submitting}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="e.g., alex@example.com"
              className="w-full rounded-xl border border-navy-200 bg-white px-3.5 py-2.5 text-sm text-navy-900 focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
            />
          </div>

          <div>
            <label htmlFor="reg-pw" className="block text-xs font-semibold text-navy-700 mb-1">
              Password
            </label>
            <div className="relative">
              <input
                id="reg-pw"
                type={showPw ? 'text' : 'password'}
                autoComplete="new-password"
                disabled={submitting}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Create a strong password"
                className="w-full rounded-xl border border-navy-200 bg-white py-2.5 pl-3.5 pr-10 text-sm text-navy-900 focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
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
            {password && (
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
                      <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden="true" />
                      <span>{c.label}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div>
            <label htmlFor="reg-cpw" className="block text-xs font-semibold text-navy-700 mb-1">
              Confirm Password
            </label>
            <input
              id="reg-cpw"
              type={showPw ? 'text' : 'password'}
              autoComplete="new-password"
              disabled={submitting}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Re-enter your password"
              className="w-full rounded-xl border border-navy-200 bg-white px-3.5 py-2.5 text-sm text-navy-900 focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
            />
          </div>

          <button type="submit" disabled={submitting} className="btn-primary w-full py-3">
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {submitting ? 'Creating Account...' : 'Create Account'}
          </button>

          <p className="text-center text-xs text-navy-600">
            Already have an account?{' '}
            <Link to="/login" className="font-semibold text-clinical-700 hover:underline">
              Sign In
            </Link>
          </p>
        </form>

        <p className="text-center text-[11px] text-navy-500 leading-relaxed">
          All newly registered accounts receive the standard <strong>Reviewer</strong> role. Do not
          enter real personal or patient data.
        </p>
      </div>
    </div>
  )
}
