import { Suspense, lazy } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'

import { NotFoundPage } from '@/app/not-found'
import { ProtectedRoute } from '@/app/protected-route'
import { LoadingSkeleton } from '@/components/shared/LoadingSkeleton'

const LoginPage = lazy(() =>
  import('@/features/auth/LoginPage').then((m) => ({ default: m.LoginPage })),
)
const AppShell = lazy(() =>
  import('@/components/layout/AppShell').then((m) => ({ default: m.AppShell })),
)

const DashboardPage = lazy(() =>
  import('@/features/dashboard').then((m) => ({ default: m.DashboardPage })),
)
const ProjectsPage = lazy(() =>
  import('@/features/projects/ProjectsPage').then((m) => ({ default: m.ProjectsPage })),
)
const ProjectDetailPage = lazy(() =>
  import('@/features/projects/ProjectDetailPage').then((m) => ({ default: m.ProjectDetailPage })),
)
const RegisterProjectWizardPage = lazy(() =>
  import('@/features/projects/wizard/RegisterProjectWizardPage').then((m) => ({
    default: m.RegisterProjectWizardPage,
  })),
)
const LiveScanPage = lazy(() =>
  import('@/features/assessments/LiveScanPage').then((m) => ({ default: m.LiveScanPage })),
)
const ScansListPage = lazy(() =>
  import('@/features/assessments/ScansListPage').then((m) => ({ default: m.ScansListPage })),
)
const FindingsPage = lazy(() =>
  import('@/features/findings/FindingsPage').then((m) => ({ default: m.FindingsPage })),
)
const FindingDetailPage = lazy(() =>
  import('@/features/findings/FindingDetailPage').then((m) => ({ default: m.FindingDetailPage })),
)
const ReportsPage = lazy(() =>
  import('@/features/reports').then((m) => ({ default: m.ReportsPage })),
)
const RetestPage = lazy(() =>
  import('@/features/retesting').then((m) => ({ default: m.RetestPage })),
)
const AuditLogsPage = lazy(() =>
  import('@/features/audit-logs').then((m) => ({ default: m.AuditLogsPage })),
)
const AiSettingsPage = lazy(() =>
  import('@/features/ai-settings').then((m) => ({ default: m.AiSettingsPage })),
)

function RouteFallback() {
  return (
    <div className="space-y-6">
      <LoadingSkeleton variant="card" count={2} />
      <LoadingSkeleton variant="table-row" count={5} columns={4} />
    </div>
  )
}

export function AppRouter() {
  return (
    <BrowserRouter>
      <Suspense fallback={<RouteFallback />}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />

          <Route element={<ProtectedRoute />}>
            <Route element={<AppShell />}>
              <Route path="/" element={<Navigate to="/dashboard" replace />} />
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/projects" element={<ProjectsPage />} />
              <Route
                path="/projects/new"
                element={<Navigate to="/projects/new/details" replace />}
              />
              <Route path="/projects/new/:step" element={<RegisterProjectWizardPage />} />
              <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
              <Route path="/scans" element={<ScansListPage />} />
              <Route path="/scans/:jobId" element={<LiveScanPage />} />
              <Route path="/scans/:jobId/retest" element={<RetestPage />} />
              <Route path="/findings" element={<FindingsPage />} />
              <Route path="/findings/:findingId" element={<FindingDetailPage />} />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/retesting" element={<RetestPage />} />
              <Route path="/retest/:projectId" element={<RetestPage />} />

              <Route element={<ProtectedRoute requiredRole="head" />}>
                <Route path="/audit-logs" element={<AuditLogsPage />} />
                <Route path="/ai-settings" element={<AiSettingsPage />} />
              </Route>

              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Route>
        </Routes>
      </Suspense>
    </BrowserRouter>
  )
}
