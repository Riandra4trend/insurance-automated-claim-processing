import { lazy } from 'react'
import { Route, Routes } from 'react-router-dom'
import { CallbackPage } from './auth/CallbackPage'
import { HomeRedirect, NoAccessPage, RequireAuth, RequireRole } from './auth/guards'
import { LoginPage } from './auth/LoginPage'
import { RegisterPage } from './auth/RegisterPage'
import { STAFF_ROLES } from './auth/roles'
import { AppShell } from './components/Layout'
import { AdminIndex, AdminLayout } from './pages/admin/AdminLayout'
import { NotFoundPage } from './pages/NotFoundPage'
import { ClaimStatusPage } from './pages/portal/ClaimStatusPage'
import { MyClaimsPage } from './pages/portal/MyClaimsPage'
import { NewClaimPage } from './pages/portal/NewClaimWizard'

// Staff and admin screens are split into their own chunks; the policyholder portal and sign-in load eagerly.
const AuditPage = lazy(() => import('./pages/admin/AuditPage').then((m) => ({ default: m.AuditPage })))
const ChecklistsPage = lazy(() => import('./pages/admin/ChecklistsPage').then((m) => ({ default: m.ChecklistsPage })))
const DataPage = lazy(() => import('./pages/admin/DataPage').then((m) => ({ default: m.DataPage })))
const PricingPage = lazy(() => import('./pages/admin/PricingPage').then((m) => ({ default: m.PricingPage })))
const RuleEditorPage = lazy(() => import('./pages/admin/RuleEditorPage').then((m) => ({ default: m.RuleEditorPage })))
const RulesListPage = lazy(() => import('./pages/admin/RulesListPage').then((m) => ({ default: m.RulesListPage })))
const SettingsPage = lazy(() => import('./pages/admin/SettingsPage').then((m) => ({ default: m.SettingsPage })))
const UsersPage = lazy(() => import('./pages/admin/UsersPage').then((m) => ({ default: m.UsersPage })))
const WebhooksPage = lazy(() => import('./pages/admin/WebhooksPage').then((m) => ({ default: m.WebhooksPage })))
const NewClaimForCustomerPage = lazy(() => import('./pages/officer/NewClaimForCustomerPage').then((m) => ({ default: m.NewClaimForCustomerPage })))
const QueuePage = lazy(() => import('./pages/officer/QueuePage').then((m) => ({ default: m.QueuePage })))
const WorkbenchPage = lazy(() => import('./pages/officer/workbench/WorkbenchPage').then((m) => ({ default: m.WorkbenchPage })))
const GraphPage = lazy(() => import('./pages/siu/GraphPage').then((m) => ({ default: m.GraphPage })))
const SiuQueuePage = lazy(() => import('./pages/siu/SiuQueuePage').then((m) => ({ default: m.SiuQueuePage })))
const ApprovalsPage = lazy(() => import('./pages/supervisor/ApprovalsPage').then((m) => ({ default: m.ApprovalsPage })))
const AuditSamplePage = lazy(() => import('./pages/supervisor/AuditSamplePage').then((m) => ({ default: m.AuditSamplePage })))
const DashboardPage = lazy(() => import('./pages/supervisor/DashboardPage').then((m) => ({ default: m.DashboardPage })))
const SurveysPage = lazy(() => import('./pages/surveyor/SurveysPage').then((m) => ({ default: m.SurveysPage })))

/**
 * Routes. Navigation is role-based (a user sees the union of the menus of all their roles) and every route
 * subtree is guarded by the roles the backend accepts for it.
 */
export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/auth/callback" element={<CallbackPage />} />

      <Route
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      >
        <Route index element={<HomeRedirect />} />
        <Route path="/no-access" element={<NoAccessPage />} />

        {/* policyholder portal */}
        <Route element={<RequireRole roles={['policyholder']} />}>
          <Route path="/my/claims" element={<MyClaimsPage />} />
          <Route path="/my/claims/new" element={<NewClaimPage />} />
          <Route path="/my/claims/:claimId" element={<ClaimStatusPage />} />
        </Route>

        {/* claims officers */}
        <Route element={<RequireRole roles={['officer', 'supervisor', 'committee']} />}>
          <Route path="/queue" element={<QueuePage />} />
        </Route>
        <Route element={<RequireRole roles={['officer', 'supervisor']} />}>
          <Route path="/intake" element={<NewClaimForCustomerPage />} />
        </Route>
        <Route element={<RequireRole roles={STAFF_ROLES} />}>
          <Route path="/work/:claimId" element={<WorkbenchPage />} />
        </Route>

        {/* supervisors & committee */}
        <Route element={<RequireRole roles={['supervisor', 'committee']} />}>
          <Route path="/approvals" element={<ApprovalsPage />} />
          <Route path="/audit-sample" element={<AuditSamplePage />} />
        </Route>
        <Route element={<RequireRole roles={['supervisor', 'committee', 'siu', 'admin']} />}>
          <Route path="/dashboard" element={<DashboardPage />} />
        </Route>

        {/* SIU */}
        <Route element={<RequireRole roles={['siu']} />}>
          <Route path="/siu" element={<SiuQueuePage />} />
        </Route>
        <Route element={<RequireRole roles={['siu', 'supervisor', 'officer']} />}>
          <Route path="/graph/:claimId" element={<GraphPage />} />
        </Route>

        {/* surveyors */}
        <Route element={<RequireRole roles={['surveyor', 'supervisor']} />}>
          <Route path="/surveys" element={<SurveysPage />} />
        </Route>

        {/* administration */}
        <Route
          path="/admin"
          element={
            <RequireRole roles={['admin', 'siu', 'supervisor']}>
              <AdminLayout />
            </RequireRole>
          }
        >
          <Route index element={<AdminIndex />} />
          <Route element={<RequireRole roles={['admin', 'siu']} />}>
            <Route path="rules" element={<RulesListPage />} />
            <Route path="rules/:key" element={<RuleEditorPage />} />
          </Route>
          <Route element={<RequireRole roles={['admin']} />}>
            <Route path="checklists" element={<ChecklistsPage />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="users" element={<UsersPage />} />
            <Route path="pricing" element={<PricingPage />} />
            <Route path="webhooks" element={<WebhooksPage />} />
            <Route path="data" element={<DataPage />} />
          </Route>
          <Route element={<RequireRole roles={['admin', 'supervisor']} />}>
            <Route path="audit" element={<AuditPage />} />
          </Route>
        </Route>

        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}
