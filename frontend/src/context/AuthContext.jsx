import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import {
  authLogin,
  authLogout,
  authMe,
  authRegister,
  authUpdateProfile,
  clearCsrfToken,
  getErrorMessage,
  setCsrfToken,
  setSessionExpiredHandler,
} from '../services/api'

const AuthContext = createContext(null)
const CHANNEL_NAME = 'mri_auth_channel'

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)
  const [authError, setAuthError] = useState('')
  const [sessionMessage, setSessionMessage] = useState('')
  const channelRef = useRef(null)

  const broadcast = useCallback((type, payload = null) => {
    try {
      channelRef.current?.postMessage({ type, payload })
    } catch {
      // BroadcastChannel unavailable in older browsers
    }
  }, [])

  const refreshUser = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true)
    setAuthError('')
    try {
      const res = await authMe()
      if (res?.csrf_token) setCsrfToken(res.csrf_token)
      setUser(res.user || null)
      return res.user || null
    } catch (err) {
      const status = err?.response?.status
      if (status === 401 || status === 403) {
        clearCsrfToken()
        setUser(null)
      } else {
        // Network failure or backend offline: report error cleanly instead of pretending credentials are wrong
        setAuthError(getErrorMessage(err, 'Unable to verify session.'))
      }
      return null
    } finally {
      if (!silent) setLoading(false)
    }
  }, [])

  useEffect(() => {
    refreshUser()

    setSessionExpiredHandler((msg) => {
      clearCsrfToken()
      setUser(null)
      setSessionMessage(msg || 'Your session has expired. Please sign in again.')
      broadcast('logout')
    })

    // Sync login/logout/profile updates across open browser tabs
    if (typeof BroadcastChannel !== 'undefined') {
      const ch = new BroadcastChannel(CHANNEL_NAME)
      channelRef.current = ch
      ch.onmessage = (event) => {
        const { type, payload } = event.data || {}
        if (type === 'logout') {
          clearCsrfToken()
          setUser(null)
        } else if (type === 'user_updated' && payload) {
          setUser(payload)
        } else if (type === 'login') {
          refreshUser({ silent: true })
        }
      }
    }

    return () => {
      setSessionExpiredHandler(null)
      channelRef.current?.close()
    }
  }, [refreshUser, broadcast])

  const login = useCallback(
    async (identifier, password, rememberMe = false) => {
      setSessionMessage('')
      setAuthError('')
      const res = await authLogin(identifier, password, rememberMe)
      if (res?.csrf_token) setCsrfToken(res.csrf_token)
      setUser(res.user)
      broadcast('login')
      return res
    },
    [broadcast]
  )

  const register = useCallback(
    async (payload) => {
      setSessionMessage('')
      setAuthError('')
      const res = await authRegister(payload)
      if (res?.csrf_token) setCsrfToken(res.csrf_token)
      setUser(res.user)
      broadcast('login')
      return res
    },
    [broadcast]
  )

  const updateProfile = useCallback(
    async (payload) => {
      const res = await authUpdateProfile(payload)
      setUser(res.user)
      broadcast('user_updated', res.user)
      return res
    },
    [broadcast]
  )

  const logout = useCallback(async () => {
    try {
      await authLogout()
    } finally {
      clearCsrfToken()
      setUser(null)
      setSessionMessage('')
      broadcast('logout')
    }
  }, [broadcast])

  const clearSessionMessage = useCallback(() => setSessionMessage(''), [])

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        authError,
        sessionMessage,
        login,
        register,
        logout,
        updateProfile,
        refreshUser,
        clearSessionMessage,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
