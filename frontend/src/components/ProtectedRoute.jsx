import { AlertCircle, Loader2, RefreshCw } from 'lucide-react'
import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

export default function ProtectedRoute({ children, requireAdmin = false }) {
  const { user, loading, authError, refreshUser } = useAuth()
  const location = useLocation()

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#f4f8fc] text-navy-600">
        <div className="flex items-center gap-2.5 rounded-2xl bg-white px-5 py-3 shadow-card text-sm font-medium">
          <Loader2 className="h-4 w-4 animate-spin text-clinical-600" />
          Verifying session...
        </div>
      </div>
    )
  }

  if (!user && authError) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#f4f8fc] px-4">
        <div className="card max-w-md w-full p-6 text-center space-y-4">
          <AlertCircle className="mx-auto h-10 w-10 text-red-500" />
          <h2 className="text-lg font-bold text-navy-900">Unable to Reach Server</h2>
          <p className="text-xs text-navy-600 leading-relaxed">{authError}</p>
          <button onClick={() => refreshUser()} className="btn-primary inline-flex text-xs">
            <RefreshCw className="h-3.5 w-3.5" />
            Retry Connection
          </button>
        </div>
      </div>
    )
  }

  if (!user) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />
  }

  if (requireAdmin && user.role !== 'admin') {
    return <Navigate to="/" replace />
  }

  return children
}
