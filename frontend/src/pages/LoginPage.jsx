import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { AlertCircle, Brain, Eye, EyeOff, Loader2, Lock, User } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../components/ToastContext'
import { getErrorMessage } from '../services/api'

export default function LoginPage() {
  const { login, sessionMessage, clearSessionMessage } = useAuth()
  const { showToast } = useToast()
  const navigate = useNavigate()
  const location = useLocation()
  const redirectTo = location.state?.from || '/'

  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [rememberMe, setRememberMe] = useState(false)
  const [showPw, setShowPw] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  async function handleSubmit(e) {
    e.preventDefault()
    if (submitting) return
    setError('')
    clearSessionMessage()

    if (!identifier.trim() || !password) {
      setError('Please enter your username or email and your password.')
      return
    }
    setSubmitting(true)
    try {
      const res = await login(identifier.trim(), password, rememberMe)
      showToast(`Welcome back, ${res.user.full_name || res.user.username}!`, 'success')
      navigate(redirectTo, { replace: true })
    } catch (err) {
      setError(getErrorMessage(err, 'Incorrect username/email or password.'))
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
          <h1 className="text-2xl font-bold text-navy-900">Sign In</h1>
          <p className="text-sm text-navy-600">
            Access your Brain MRI Review Assistant workspace
          </p>
        </div>

        <form onSubmit={handleSubmit} className="card p-6 sm:p-8 space-y-4" noValidate>
          {sessionMessage && (
            <div role="status" className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs font-medium text-amber-900">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
              <span>{sessionMessage}</span>
            </div>
          )}

          {error && (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}

          <div className="space-y-1.5">
            <label htmlFor="login-id" className="block text-xs font-semibold text-navy-700">
              Username or Email
            </label>
            <div className="relative">
              <User className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-navy-400" aria-hidden="true" />
              <input
                id="login-id"
                type="text"
                autoComplete="username"
                disabled={submitting}
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="Enter username or email address"
                className="w-full rounded-xl border border-navy-200 bg-white py-2.5 pl-9 pr-3 text-sm text-navy-900 focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="login-pw" className="block text-xs font-semibold text-navy-700">
              Password
            </label>
            <div className="relative">
              <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-navy-400" aria-hidden="true" />
              <input
                id="login-pw"
                type={showPw ? 'text' : 'password'}
                autoComplete="current-password"
                disabled={submitting}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your password"
                className="w-full rounded-xl border border-navy-200 bg-white py-2.5 pl-9 pr-10 text-sm text-navy-900 focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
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
          </div>

          <div className="flex items-center justify-between text-xs">
            <label className="inline-flex items-center gap-2 text-navy-700 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={rememberMe}
                onChange={(e) => setRememberMe(e.target.checked)}
                disabled={submitting}
                className="h-4 w-4 rounded border-navy-300 text-clinical-600 focus:ring-clinical-500"
              />
              <span>Remember me</span>
            </label>
            <Link to="/forgot-password" className="font-semibold text-clinical-700 hover:underline">
              Forgot Password?
            </Link>
          </div>

          <button type="submit" disabled={submitting} className="btn-primary w-full py-3">
            {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {submitting ? 'Signing in...' : 'Sign In'}
          </button>

          <p className="text-center text-xs text-navy-600">
            Don&apos;t have an account?{' '}
            <Link to="/register" className="font-semibold text-clinical-700 hover:underline">
              Create Account
            </Link>
          </p>
        </form>

        <p className="text-center text-[11px] text-navy-500 leading-relaxed">
          Educational hackathon prototype — use fictional account information only. Application
          accounts do not represent verified medical qualifications.
        </p>
      </div>
    </div>
  )
}
