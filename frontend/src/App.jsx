import { Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import { ToastProvider } from './components/ToastContext'
import ProtectedRoute from './components/ProtectedRoute'
import Layout from './components/Layout'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import ForgotPasswordPage from './pages/ForgotPasswordPage'
import ResetPasswordPage from './pages/ResetPasswordPage'
import DashboardPage from './pages/DashboardPage'
import UploadPage from './pages/UploadPage'
import AnalysisPage from './pages/AnalysisPage'
import SummaryPage from './pages/SummaryPage'
import HumanVerificationPage from './pages/HumanVerificationPage'
import HistoryPage from './pages/HistoryPage'
import EvaluationPage from './pages/EvaluationPage'
import ProfilePage from './pages/ProfilePage'
import AdminPage from './pages/AdminPage'

function ProtectedShell({ children, requireAdmin = false }) {
  return (
    <ProtectedRoute requireAdmin={requireAdmin}>
      <Layout>{children}</Layout>
    </ProtectedRoute>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <Routes>
          {/* Public routes */}
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />

          {/* Protected routes */}
          <Route path="/" element={<ProtectedShell><DashboardPage /></ProtectedShell>} />
          <Route path="/upload" element={<ProtectedShell><UploadPage /></ProtectedShell>} />
          <Route path="/viewer" element={<ProtectedShell><AnalysisPage /></ProtectedShell>} />
          <Route path="/viewer/:analysisId" element={<ProtectedShell><AnalysisPage /></ProtectedShell>} />
          <Route path="/analysis" element={<ProtectedShell><AnalysisPage /></ProtectedShell>} />
          <Route path="/analysis/:scanId" element={<ProtectedShell><AnalysisPage /></ProtectedShell>} />
          <Route path="/summary" element={<ProtectedShell><SummaryPage /></ProtectedShell>} />
          <Route path="/summary/:analysisId" element={<ProtectedShell><SummaryPage /></ProtectedShell>} />
          <Route path="/reviews" element={<ProtectedShell><HumanVerificationPage /></ProtectedShell>} />
          <Route path="/reviews/:analysisId" element={<ProtectedShell><HumanVerificationPage /></ProtectedShell>} />
          <Route path="/history" element={<ProtectedShell><HistoryPage /></ProtectedShell>} />
          <Route path="/evaluation" element={<ProtectedShell><EvaluationPage /></ProtectedShell>} />
          <Route path="/profile" element={<ProtectedShell><ProfilePage /></ProtectedShell>} />
          <Route path="/settings" element={<ProtectedShell><ProfilePage /></ProtectedShell>} />
          <Route path="/admin" element={<ProtectedShell requireAdmin><AdminPage /></ProtectedShell>} />

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </ToastProvider>
    </AuthProvider>
  )
}
