import axios from 'axios'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || ''

// In-memory CSRF token (works across ports/origins; never stored in localStorage)
let inMemoryCsrfToken = ''

export function setCsrfToken(token) {
  if (typeof token === 'string' && token) {
    inMemoryCsrfToken = token
  }
}

export function clearCsrfToken() {
  inMemoryCsrfToken = ''
}

function readCookie(name) {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`))
  return match ? decodeURIComponent(match[1]) : ''
}

export function getActiveCsrfToken() {
  return inMemoryCsrfToken || readCookie('mri_csrf_token') || ''
}

let onSessionExpired = null
export function setSessionExpiredHandler(fn) {
  onSessionExpired = fn
}

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 180000,
  withCredentials: true,
})

// Single-flight refresh control to prevent infinite 401 loops or race conditions
let isRefreshing = false
let refreshQueue = []

function resolveRefreshQueue(error, newCsrf) {
  refreshQueue.forEach((p) => {
    if (error) p.reject(error)
    else p.resolve(newCsrf)
  })
  refreshQueue = []
}

api.interceptors.request.use((config) => {
  const method = (config.method || 'get').toLowerCase()
  if (['post', 'put', 'patch', 'delete'].includes(method)) {
    const csrf = getActiveCsrfToken()
    if (csrf) {
      config.headers['X-CSRF-Token'] = csrf
    }
  }
  return config
})

const NO_REFRESH_PATHS = [
  '/api/auth/login',
  '/api/auth/register',
  '/api/auth/refresh',
  '/api/auth/logout',
  '/api/auth/forgot-password',
  '/api/auth/reset-password',
]

api.interceptors.response.use(
  (res) => {
    if (res?.data?.csrf_token) {
      setCsrfToken(res.data.csrf_token)
    }
    return res
  },
  async (err) => {
    const status = err?.response?.status
    const originalRequest = err?.config || {}
    const url = originalRequest.url || ''

    const shouldAttemptRefresh =
      status === 401 &&
      !originalRequest._retry &&
      !NO_REFRESH_PATHS.some((p) => url.includes(p))

    if (!shouldAttemptRefresh) {
      return Promise.reject(err)
    }

    if (isRefreshing) {
      return new Promise((resolve, reject) => {
        refreshQueue.push({
          resolve: (newCsrf) => {
            originalRequest._retry = true
            if (newCsrf) {
              originalRequest.headers = originalRequest.headers || {}
              originalRequest.headers['X-CSRF-Token'] = newCsrf
            }
            resolve(api(originalRequest))
          },
          reject,
        })
      })
    }

    originalRequest._retry = true
    isRefreshing = true

    try {
      const refreshRes = await axios.post(
        `${API_BASE_URL}/api/auth/refresh`,
        {},
        {
          withCredentials: true,
          headers: getActiveCsrfToken() ? { 'X-CSRF-Token': getActiveCsrfToken() } : {},
          timeout: 15000,
        }
      )
      const newCsrf = refreshRes?.data?.csrf_token || ''
      if (newCsrf) setCsrfToken(newCsrf)
      resolveRefreshQueue(null, newCsrf)
      if (newCsrf) {
        originalRequest.headers = originalRequest.headers || {}
        originalRequest.headers['X-CSRF-Token'] = newCsrf
      }
      return api(originalRequest)
    } catch (refreshErr) {
      resolveRefreshQueue(refreshErr, '')
      clearCsrfToken()
      if (!url.includes('/api/auth/me') && onSessionExpired) {
        onSessionExpired('Your session has expired. Please sign in again.')
      }
      return Promise.reject(refreshErr)
    } finally {
      isRefreshing = false
    }
  }
)

export function getErrorMessage(err, fallback = 'An unexpected error occurred.') {
  if (!err) return fallback
  if (!err.response) {
    if (err.code === 'ECONNABORTED') {
      return 'Request timed out. Please verify the backend server is responding.'
    }
    return 'Unable to reach the backend server. Please check that FastAPI is running.'
  }
  const status = err.response.status
  const detail = err.response.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail) && detail.length > 0 && detail[0]?.msg) return detail[0].msg
  if (status === 401) return 'Unauthorized — please sign in again.'
  if (status === 403) return 'You do not have permission to perform this action.'
  if (status === 404) return 'The requested resource was not found.'
  if (status === 409) return 'An account with those details already exists.'
  if (status === 429) return 'Too many requests. Please wait and try again.'
  if (status >= 500) return 'Unexpected server error. Please try again shortly.'
  return fallback
}

export function getImageUrl(relativePath) {
  if (!relativePath) return ''
  if (relativePath.startsWith('http')) return relativePath
  return `${API_BASE_URL}${relativePath}`
}

// --- Health ---
export const checkHealth = async () => (await api.get('/api/health')).data

// --- Auth ---
export const authMe = async () => (await api.get('/api/auth/me')).data
export const authRefresh = async () => (await api.post('/api/auth/refresh')).data
export const authLogin = async (identifier, password, rememberMe = false) =>
  (await api.post('/api/auth/login', { identifier, password, remember_me: rememberMe })).data
export const authRegister = async (payload) =>
  (await api.post('/api/auth/register', payload)).data
export const authLogout = async () => (await api.post('/api/auth/logout')).data
export const authUpdateProfile = async (payload) =>
  (await api.put('/api/auth/profile', payload)).data
export const authChangePassword = async (payload) =>
  (await api.post('/api/auth/change-password', payload)).data
export const authForgotPassword = async (identifier) =>
  (await api.post('/api/auth/forgot-password', { identifier })).data
export const authResetPassword = async (payload) =>
  (await api.post('/api/auth/reset-password', payload)).data
export const authGetDevOutbox = async () => (await api.get('/api/auth/dev-outbox')).data
export const authClearDevOutbox = async () => (await api.delete('/api/auth/dev-outbox')).data

// --- Dashboard ---
export const getDashboardStats = async () => (await api.get('/api/dashboard/stats')).data

// --- Batch Upload & Analysis ---
export async function uploadBatch(files, sessionName, onUploadProgress) {
  const formData = new FormData()
  for (const file of files) {
    formData.append('files', file)
  }
  if (sessionName && sessionName.trim()) {
    formData.append('session_name', sessionName.trim())
  }
  const { data } = await api.post('/api/upload/batch', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress,
  })
  return data
}

export const analyzeBatch = async (analysisId) =>
  (await api.post('/api/analyze/batch', { analysis_id: analysisId })).data

export const getAnalysis = async (analysisId) =>
  (await api.get(`/api/analysis/${analysisId}`)).data

export const getAnalysisImages = async (analysisId, statusFilter = 'all') =>
  (await api.get(`/api/analysis/${analysisId}/images`, { params: { status_filter: statusFilter } })).data

export const generateAnalysisSummary = async (analysisId, forceRegenerate = false) =>
  (await api.post(`/api/analysis/${analysisId}/summary`, { force_regenerate: forceRegenerate })).data

export const submitHumanReview = async (analysisId, payload) =>
  (await api.post(`/api/analysis/${analysisId}/review`, payload)).data

export const getAnalysisHistory = async (params = {}) =>
  (await api.get('/api/analysis/history', { params })).data

export const deleteAnalysis = async (analysisId) =>
  (await api.delete(`/api/analysis/${analysisId}`)).data

export async function downloadPdfReport(analysisId) {
  const res = await api.get(`/api/analysis/${analysisId}/report`, {
    responseType: 'blob',
  })
  const blob = new Blob([res.data], { type: 'application/pdf' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `mri_review_report_${analysisId.slice(0, 8)}.pdf`
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

// --- Evaluation & Test Samples ---
export const getModelEvaluation = async () => (await api.get('/api/model/evaluation')).data
export const reevaluateSummary = async (analysisId, summaryId) =>
  (await api.post('/api/evaluation/summary', { analysis_id: analysisId, summary_id: summaryId })).data
export const getDatasetSamples = async () => (await api.get('/api/dataset/samples')).data

// --- Admin ---
export const adminListUsers = async () => (await api.get('/api/admin/users')).data
export const adminToggleUser = async (userId) =>
  (await api.post(`/api/admin/users/${userId}/toggle-active`)).data
export const adminGetStats = async () => (await api.get('/api/admin/stats')).data
export const adminGetSettings = async () => (await api.get('/api/admin/settings')).data
export const adminUpdateSetting = async (key, payload) =>
  (await api.put(`/api/admin/settings/${key}`, payload)).data

export default api
