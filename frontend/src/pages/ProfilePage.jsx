import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  Calendar,
  KeyRound,
  Loader2,
  LogOut,
  Mail,
  Save,
  Shield,
  User,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../components/ToastContext'
import { authChangePassword, getErrorMessage } from '../services/api'
import { evaluatePasswordStrength } from './RegisterPage'

export default function ProfilePage() {
  const { user, updateProfile, logout } = useAuth()
  const { showToast } = useToast()
  const navigate = useNavigate()

  // Edit profile state
  const [fullName, setFullName] = useState('')
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [profileCurrentPw, setProfileCurrentPw] = useState('')
  const [savingProfile, setSavingProfile] = useState(false)
  const [profileError, setProfileError] = useState('')

  // Change password state
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [savingPw, setSavingPw] = useState(false)
  const [pwError, setPwError] = useState('')

  useEffect(() => {
    if (user) {
      setFullName(user.full_name || user.display_name || '')
      setUsername(user.username || '')
      setEmail(user.email || '')
    }
  }, [user])

  const strength = evaluatePasswordStrength(newPassword)

  async function handleSaveProfile(e) {
    e.preventDefault()
    if (savingProfile) return
    setProfileError('')
    if (!profileCurrentPw) {
      setProfileError('Please enter your current password to confirm profile changes.')
      return
    }
    setSavingProfile(true)
    try {
      await updateProfile({
        full_name: fullName.trim(),
        username: username.trim(),
        email: email.trim(),
        current_password: profileCurrentPw,
      })
      setProfileCurrentPw('')
      showToast('Profile details updated across the application.', 'success')
    } catch (err) {
      setProfileError(getErrorMessage(err, 'Failed to update profile.'))
    } finally {
      setSavingProfile(false)
    }
  }

  async function handleChangePassword(e) {
    e.preventDefault()
    if (savingPw) return
    setPwError('')
    if (!strength.isStrong) {
      setPwError('Please meet all password strength requirements.')
      return
    }
    if (newPassword !== confirmPassword) {
      setPwError('New passwords do not match.')
      return
    }
    setSavingPw(true)
    try {
      const res = await authChangePassword({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      })
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      showToast(res.message || 'Password updated successfully.', 'success')
    } catch (err) {
      setPwError(getErrorMessage(err, 'Could not update password.'))
    } finally {
      setSavingPw(false)
    }
  }

  async function handleLogout() {
    await logout()
    navigate('/login', { replace: true })
  }

  const displayName = user?.full_name || user?.display_name || user?.username || ''
  const initials =
    user?.initials ||
    displayName
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((p) => p[0])
      .join('')
      .toUpperCase() ||
    'U'

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-navy-900">Profile &amp; Account Settings</h1>
          <p className="mt-0.5 text-sm text-navy-600">
            View and manage your stored account details and security settings.
          </p>
        </div>
        <button onClick={handleLogout} className="btn-secondary text-red-700 border-red-200 hover:bg-red-50">
          <LogOut className="h-4 w-4" />
          Sign Out
        </button>
      </div>

      {/* Identity Overview Card */}
      <div className="card p-6 flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-4">
          <div className="flex h-16 w-16 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-clinical-600 to-navy-800 text-xl font-bold text-white shadow-sm">
            {initials}
          </div>
          <div>
            <h2 className="text-xl font-bold text-navy-900">{displayName}</h2>
            <p className="text-sm text-navy-600">@{user?.username}</p>
            <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1 rounded-full bg-clinical-50 border border-clinical-200 px-2.5 py-0.5 font-semibold text-clinical-800">
                <Shield className="h-3 w-3" />
                {user?.role_label || 'Reviewer'}
              </span>
              {user?.email && (
                <span className="inline-flex items-center gap-1 text-navy-500">
                  <Mail className="h-3.5 w-3.5" />
                  {user.email}
                </span>
              )}
              {user?.created_at && (
                <span className="inline-flex items-center gap-1 text-navy-500">
                  <Calendar className="h-3.5 w-3.5" />
                  Joined {new Date(user.created_at).toLocaleDateString()}
                </span>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Edit Profile Form */}
        <form onSubmit={handleSaveProfile} className="card p-6 space-y-4">
          <div className="flex items-center gap-2">
            <User className="h-5 w-5 text-clinical-700" />
            <h2 className="text-base font-bold text-navy-900">Edit Profile Information</h2>
          </div>

          {profileError && (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{profileError}</span>
            </div>
          )}

          <div>
            <label htmlFor="pf-name" className="block text-xs font-semibold text-navy-700 mb-1">
              Full Name
            </label>
            <input
              id="pf-name"
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full rounded-xl border border-navy-200 px-3.5 py-2 text-sm focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
              required
            />
          </div>

          <div>
            <label htmlFor="pf-user" className="block text-xs font-semibold text-navy-700 mb-1">
              Username
            </label>
            <input
              id="pf-user"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded-xl border border-navy-200 px-3.5 py-2 text-sm focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
              required
            />
          </div>

          <div>
            <label htmlFor="pf-email" className="block text-xs font-semibold text-navy-700 mb-1">
              Email Address
            </label>
            <input
              id="pf-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-xl border border-navy-200 px-3.5 py-2 text-sm focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
              required
            />
          </div>

          <div>
            <label htmlFor="pf-cpw" className="block text-xs font-semibold text-navy-700 mb-1">
              Current Password (required to save changes)
            </label>
            <input
              id="pf-cpw"
              type="password"
              value={profileCurrentPw}
              onChange={(e) => setProfileCurrentPw(e.target.value)}
              placeholder="Confirm with your current password"
              className="w-full rounded-xl border border-navy-200 px-3.5 py-2 text-sm focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
              required
            />
          </div>

          <button type="submit" disabled={savingProfile} className="btn-primary">
            {savingProfile ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {savingProfile ? 'Saving...' : 'Save Profile Changes'}
          </button>
        </form>

        {/* Change Password Form */}
        <form onSubmit={handleChangePassword} className="card p-6 space-y-4">
          <div className="flex items-center gap-2">
            <KeyRound className="h-5 w-5 text-clinical-700" />
            <h2 className="text-base font-bold text-navy-900">Change Password</h2>
          </div>

          {pwError && (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{pwError}</span>
            </div>
          )}

          <div>
            <label htmlFor="cp-curr" className="block text-xs font-semibold text-navy-700 mb-1">
              Current Password
            </label>
            <input
              id="cp-curr"
              type="password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              className="w-full rounded-xl border border-navy-200 px-3.5 py-2 text-sm focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
              required
            />
          </div>

          <div>
            <label htmlFor="cp-new" className="block text-xs font-semibold text-navy-700 mb-1">
              New Password
            </label>
            <input
              id="cp-new"
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full rounded-xl border border-navy-200 px-3.5 py-2 text-sm focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
              required
            />
            {newPassword && (
              <div className="mt-1.5 flex items-center gap-2">
                <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-navy-100">
                  <div
                    className={`h-full transition-all ${strength.barColor}`}
                    style={{ width: `${(strength.score / 4) * 100}%` }}
                  />
                </div>
                <span className="text-[11px] font-semibold text-navy-600">{strength.label}</span>
              </div>
            )}
          </div>

          <div>
            <label htmlFor="cp-conf" className="block text-xs font-semibold text-navy-700 mb-1">
              Confirm New Password
            </label>
            <input
              id="cp-conf"
              type="password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              className="w-full rounded-xl border border-navy-200 px-3.5 py-2 text-sm focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
              required
            />
          </div>

          <p className="text-[11px] text-navy-500">
            Changing your password automatically revokes all other active sessions.
          </p>

          <button type="submit" disabled={savingPw} className="btn-primary">
            {savingPw ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {savingPw ? 'Updating...' : 'Update Password'}
          </button>
        </form>
      </div>

      <div className="rounded-2xl border border-amber-200 bg-amber-50/90 px-4 py-3 text-xs text-amber-900">
        <strong>Educational Prototype Notice:</strong> Application accounts are for hackathon
        demonstration only and do <strong>not</strong> represent verified medical qualifications or
        clinical licensure.
      </div>
    </div>
  )
}
