import { useEffect, useState } from 'react'
import { Loader2, Shield, Users } from 'lucide-react'
import { useToast } from '../components/ToastContext'
import { adminGetStats, adminListUsers, adminToggleUser } from '../services/api'

export default function AdminPage() {
  const { showToast } = useToast()
  const [users, setUsers] = useState([])
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(true)

  async function loadAll() {
    setLoading(true)
    try {
      const [uRes, sRes] = await Promise.all([adminListUsers(), adminGetStats()])
      setUsers(uRes.users || [])
      setStats(sRes)
    } catch (err) {
      showToast(err?.response?.data?.detail || 'Failed to load admin data.', 'error')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadAll()
  }, [])

  async function handleToggle(u) {
    try {
      await adminToggleUser(u.id)
      showToast(`Updated status for ${u.username}.`, 'success')
      loadAll()
    } catch (err) {
      showToast(err?.response?.data?.detail || 'Action failed.', 'error')
    }
  }

  if (loading) {
    return (
      <div className="flex h-64 items-center justify-center gap-2 text-sm text-navy-600">
        <Loader2 className="h-5 w-5 animate-spin text-clinical-600" />
        Loading administrator console...
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-bold text-navy-900">
          <Shield className="h-6 w-6 text-clinical-700" />
          Administrator Console
        </h1>
        <p className="mt-1 text-sm text-navy-600">
          Manage registered accounts and view authorized aggregate application statistics.
        </p>
      </div>

      {stats && (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {[
            ['Registered Users', stats.total_users],
            ['Analysis Sessions', stats.total_sessions],
            ['Total Images Processed', stats.total_images],
            ['Simulated Reviews', stats.total_simulated_reviews],
          ].map(([label, val]) => (
            <div key={label} className="card p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-navy-500">{label}</p>
              <p className="mt-2 text-3xl font-bold text-navy-900">{val}</p>
            </div>
          ))}
        </div>
      )}

      <div className="card overflow-hidden">
        <div className="flex items-center gap-2 border-b border-navy-100 px-6 py-4">
          <Users className="h-4 w-4 text-clinical-700" />
          <h2 className="text-base font-bold text-navy-900">Registered Accounts</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-navy-100 text-left text-sm">
            <thead className="bg-navy-50/60 text-xs font-semibold uppercase tracking-wide text-navy-500">
              <tr>
                <th className="px-6 py-3">User</th>
                <th className="px-4 py-3">Role</th>
                <th className="px-4 py-3">Sessions</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-6 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-navy-100/70 bg-white">
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="px-6 py-3">
                    <p className="font-semibold text-navy-900">{u.full_name || u.display_name}</p>
                    <p className="text-xs text-navy-500">@{u.username} · {u.email || 'no email'}</p>
                  </td>
                  <td className="px-4 py-3 text-xs font-medium text-navy-700">{u.role_label}</td>
                  <td className="px-4 py-3 text-navy-700">{u.analysis_count}</td>
                  <td className="px-4 py-3">
                    <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${u.is_active ? 'bg-emerald-50 text-emerald-700' : 'bg-red-50 text-red-700'}`}>
                      {u.is_active ? 'Active' : 'Deactivated'}
                    </span>
                  </td>
                  <td className="px-6 py-3 text-right">
                    <button
                      onClick={() => handleToggle(u)}
                      className="btn-secondary text-xs py-1.5 px-3"
                    >
                      {u.is_active ? 'Deactivate' : 'Activate'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
