import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import {
  Activity,
  BarChart3,
  Brain,
  ChevronDown,
  ClipboardCheck,
  FileText,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  ScanLine,
  Settings,
  Shield,
  Upload,
  User,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { checkHealth } from '../services/api'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/upload', label: 'New MRI Analysis', icon: Upload },
  { to: '/viewer', label: 'MRI Image Viewer', icon: ScanLine },
  { to: '/summary', label: 'AI Review Summary', icon: FileText },
  { to: '/reviews', label: 'Human Verification', icon: ClipboardCheck },
  { to: '/history', label: 'Analysis History', icon: History },
  { to: '/evaluation', label: 'Model Evaluation', icon: BarChart3 },
  { to: '/profile', label: 'Profile & Settings', icon: User },
]

function computeInitials(user) {
  if (user?.initials) return user.initials
  const name = (user?.full_name || user?.display_name || user?.username || '').trim()
  const parts = name.split(/\s+/).filter(Boolean)
  if (parts.length >= 2) return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
  return name.slice(0, 2).toUpperCase() || 'U'
}

export default function Layout({ children }) {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [health, setHealth] = useState(null)
  const menuRef = useRef(null)
  const location = useLocation()
  const navigate = useNavigate()
  const { user, logout } = useAuth()

  useEffect(() => {
    setSidebarOpen(false)
    setMenuOpen(false)
  }, [location.pathname])

  useEffect(() => {
    function handleOutside(e) {
      if (menuRef.current && !menuRef.current.contains(e.target)) {
        setMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    return () => document.removeEventListener('mousedown', handleOutside)
  }, [])

  useEffect(() => {
    let active = true
    checkHealth()
      .then((res) => {
        if (active) setHealth(res)
      })
      .catch(() => {
        if (active) setHealth({ status: 'offline' })
      })
    return () => {
      active = false
    }
  }, [location.pathname])

  async function handleLogout() {
    setMenuOpen(false)
    await logout()
    navigate('/login', { replace: true })
  }

  const online = health?.status === 'ok'
  const fullName = user?.full_name || user?.display_name || user?.username || ''
  const initials = computeInitials(user)

  return (
    <div className="min-h-screen flex bg-[#f4f8fc] text-navy-900">
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-navy-950/40 backdrop-blur-xs lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <aside
        className={`no-print fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-navy-100 bg-white transition-transform duration-200 lg:static lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between px-5 py-5 border-b border-navy-100/80">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-clinical-600 to-navy-800 text-white shadow-sm">
              <Brain className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-sm font-bold leading-tight text-navy-900">
                Brain MRI Review
              </h1>
              <p className="text-[11px] font-medium text-clinical-600">
                AI Assistant Portal
              </p>
            </div>
          </div>
          <button
            className="rounded-lg p-1 text-navy-500 hover:bg-navy-50 lg:hidden"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close sidebar"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto space-y-1 px-3 py-4" aria-label="Main navigation">
          <p className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-navy-400">
            Workspace
          </p>
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-all ${
                  isActive
                    ? 'bg-clinical-50 text-clinical-700 shadow-xs ring-1 ring-clinical-200/70'
                    : 'text-navy-600 hover:bg-navy-50/80 hover:text-navy-900'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}

          {user?.role === 'admin' && (
            <NavLink
              to="/admin"
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-all ${
                  isActive
                    ? 'bg-clinical-50 text-clinical-700 shadow-xs ring-1 ring-clinical-200/70'
                    : 'text-navy-600 hover:bg-navy-50/80 hover:text-navy-900'
                }`
              }
            >
              <Shield className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>Admin Console</span>
            </NavLink>
          )}
        </nav>

        {/* Sidebar Dynamic User Profile Card */}
        <div className="mx-3 mb-2 rounded-2xl border border-navy-100 bg-white p-3 shadow-xs">
          <Link to="/profile" className="flex items-center gap-2.5 group">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-clinical-600 to-navy-800 text-xs font-bold text-white">
              {initials}
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-bold text-navy-900 group-hover:text-clinical-700">
                {fullName}
              </p>
              <p className="truncate text-[11px] text-navy-500">
                @{user?.username}
              </p>
            </div>
          </Link>
          {user?.email && (
            <p className="mt-1.5 truncate text-[10px] text-navy-400" title={user.email}>
              {user.email}
            </p>
          )}
          <button
            type="button"
            onClick={handleLogout}
            className="mt-2.5 flex w-full items-center justify-center gap-1.5 rounded-lg border border-red-100 bg-red-50/60 px-2 py-1.5 text-xs font-semibold text-red-700 transition hover:bg-red-100"
          >
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Sign Out</span>
          </button>
        </div>

        {/* Backend Status */}
        <div className="m-3 mt-1 rounded-2xl border border-navy-100 bg-navy-50/50 p-3 text-xs space-y-1.5">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 font-semibold text-navy-800">
              <Activity className="h-3.5 w-3.5 text-clinical-600" aria-hidden="true" />
              System Status
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                online ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-700'
              }`}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${online ? 'bg-emerald-500' : 'bg-red-500'}`} />
              {online ? 'Online' : 'Offline'}
            </span>
          </div>
          {online && (
            <div className="flex justify-between text-[11px] text-navy-600">
              <span>Model: <strong className="text-navy-800">{health.model_loaded ? 'Loaded' : 'Missing'}</strong></span>
              <span>Groq: <strong className="text-navy-800">{health.groq_configured ? 'Ready' : 'Fallback'}</strong></span>
            </div>
          )}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="no-print sticky top-0 z-20 flex items-center justify-between border-b border-navy-100/80 bg-white/85 px-4 py-3 backdrop-blur-md lg:px-8">
          <div className="flex items-center gap-3">
            <button
              className="rounded-lg p-1.5 text-navy-600 hover:bg-navy-50 lg:hidden"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div>
              <p className="text-[11px] font-medium text-navy-500">
                Simulated Clinical Decision-Support Prototype
              </p>
              <p className="text-sm font-semibold text-navy-900">
                Brain MRI Review Assistant
              </p>
            </div>
          </div>

          {/* Navbar Profile Dropdown */}
          <div className="relative" ref={menuRef}>
            <button
              type="button"
              onClick={() => setMenuOpen((v) => !v)}
              className="flex items-center gap-2.5 rounded-xl border border-navy-100 bg-white px-2.5 py-1.5 text-left transition hover:border-clinical-200 hover:bg-clinical-50/40"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
            >
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-clinical-600 to-navy-800 text-xs font-bold text-white">
                {initials}
              </div>
              <div className="hidden sm:block max-w-[160px]">
                <p className="truncate text-xs font-semibold text-navy-900">{fullName}</p>
                <p className="truncate text-[10px] text-navy-500">@{user?.username}</p>
              </div>
              <ChevronDown className="h-3.5 w-3.5 text-navy-400" aria-hidden="true" />
            </button>

            {menuOpen && (
              <div
                role="menu"
                className="absolute right-0 mt-2 w-64 rounded-2xl border border-navy-100 bg-white p-2 shadow-xl"
              >
                <div className="border-b border-navy-100 px-3 py-2.5">
                  <p className="truncate text-sm font-bold text-navy-900">{fullName}</p>
                  <p className="truncate text-xs text-navy-500">@{user?.username}</p>
                  {user?.email && (
                    <p className="truncate text-[11px] text-navy-400 mt-0.5">{user.email}</p>
                  )}
                  <span className="mt-1.5 inline-flex rounded-full bg-clinical-50 border border-clinical-200 px-2 py-0.5 text-[10px] font-semibold text-clinical-800">
                    {user?.role_label || 'Reviewer'}
                  </span>
                </div>
                <div className="pt-1.5 space-y-0.5">
                  <Link
                    to="/profile"
                    role="menuitem"
                    className="flex items-center gap-2 rounded-xl px-3 py-2 text-xs font-medium text-navy-700 hover:bg-navy-50"
                  >
                    <User className="h-3.5 w-3.5" />
                    My Profile
                  </Link>
                  <Link
                    to="/settings"
                    role="menuitem"
                    className="flex items-center gap-2 rounded-xl px-3 py-2 text-xs font-medium text-navy-700 hover:bg-navy-50"
                  >
                    <Settings className="h-3.5 w-3.5" />
                    Account Settings
                  </Link>
                  <button
                    type="button"
                    role="menuitem"
                    onClick={handleLogout}
                    className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-xs font-medium text-red-700 hover:bg-red-50"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    Sign Out
                  </button>
                </div>
              </div>
            )}
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  )
}
