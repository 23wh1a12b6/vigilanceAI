import { lazy, Suspense } from "react"
import { BrowserRouter, Navigate, Outlet, Route, Routes } from "react-router-dom"
import { AuthProvider, useAuth } from "@/auth/AuthProvider"
import { AppShell } from "@/components/AppShell"
import type { UserRole } from "@/types"

const { AuthCallbackPage, AuthPage } = {
  AuthCallbackPage: lazy(() => import("@/pages/AuthPages").then((module) => ({ default: module.AuthCallbackPage }))),
  AuthPage: lazy(() => import("@/pages/AuthPages").then((module) => ({ default: module.AuthPage }))),
}
const AccessDeniedPage = lazy(() => import("@/pages/AccessPages").then((module) => ({ default: module.AccessDeniedPage })))
const NotFoundPage = lazy(() => import("@/pages/AccessPages").then((module) => ({ default: module.NotFoundPage })))
const Dashboard = lazy(() => import("@/pages/Dashboard").then((module) => ({ default: module.Dashboard })))
const AdminDashboard = lazy(() => import("@/pages/AdminDashboard").then((module) => ({ default: module.AdminDashboard })))
const OperationsPages = () => import("@/pages/OperationsPages")
const SurveillancePage = lazy(() => OperationsPages().then((module) => ({ default: module.SurveillancePage })))
const CamerasPage = lazy(() => OperationsPages().then((module) => ({ default: module.CamerasPage })))
const AlertsPage = lazy(() => OperationsPages().then((module) => ({ default: module.AlertsPage })))
const IncidentsPage = lazy(() => OperationsPages().then((module) => ({ default: module.IncidentsPage })))
const StaffPage = lazy(() => OperationsPages().then((module) => ({ default: module.StaffPage })))
const UtilityPages = () => import("@/pages/UtilityPages")
const AnalyticsPage = lazy(() => UtilityPages().then((module) => ({ default: module.AnalyticsPage })))
const ModelStatusPage = lazy(() => UtilityPages().then((module) => ({ default: module.ModelStatusPage })))
const ProfilePage = lazy(() => UtilityPages().then((module) => ({ default: module.ProfilePage })))
const SettingsPage = lazy(() => UtilityPages().then((module) => ({ default: module.SettingsPage })))

function RequireRole({ allowed, requireAuthentication = false }: { allowed: UserRole[]; requireAuthentication?: boolean }) {
  const { session, role, loading, profileError } = useAuth()
  if (!session) return requireAuthentication ? <Navigate to="/admin/login" replace /> : <Outlet />
  if (loading) return <main className="standalone-state"><div className="loader-ring" /><p>Verifying account access…</p></main>
  if (profileError || !role || !allowed.includes(role)) return <AccessDeniedPage />
  return <Outlet />
}

function ApplicationRoutes() {
  const { session, loading } = useAuth()
  if (loading) return <main className="standalone-state"><div className="loader-ring" /><p>Verifying your session…</p></main>
  return <Suspense fallback={<main className="standalone-state"><div className="loader-ring" /><p>Loading security workspace…</p></main>}><Routes>
    <Route path="/auth/callback" element={<AuthCallbackPage />} />
    <Route path="/login" element={<AuthPage mode="login" />} />
    <Route path="/register" element={<AuthPage mode="register" />} />
    <Route path="/admin/login" element={<AuthPage mode="admin-login" />} />
    <Route path="/admin/register" element={<AuthPage mode="admin-register" />} />
    <Route element={<AppShell />}>
      <Route index element={<Dashboard />} />
      <Route element={<RequireRole allowed={["administrator"]} requireAuthentication />}>
        <Route path="admin" element={<AdminDashboard />} />
      </Route>
      <Route path="surveillance" element={<SurveillancePage />} />
      <Route path="cameras" element={<CamerasPage />} />
      <Route element={<RequireRole allowed={["administrator", "security_officer"]} />}>
        <Route path="staff" element={<StaffPage />} />
      </Route>
      <Route path="alerts" element={<AlertsPage />} />
      <Route path="incidents" element={<IncidentsPage />} />
      <Route path="analytics" element={<AnalyticsPage />} />
      <Route path="model-status" element={<ModelStatusPage />} />
      <Route path="profile" element={session ? (loading ? <div className="loading-row"><div className="loader-ring" /> Verifying profile…</div> : <ProfilePage />) : <ProfilePage />} />
      <Route element={<RequireRole allowed={["administrator"]} />}><Route path="settings" element={<SettingsPage />} /></Route>
      <Route path="access-denied" element={<AccessDeniedPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Route>
    <Route path="*" element={<NotFoundPage />} />
  </Routes></Suspense>
}

export default function App() {
  return <BrowserRouter><AuthProvider><ApplicationRoutes /></AuthProvider></BrowserRouter>
}
