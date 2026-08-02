import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AppLayout } from '../components/layout/AppLayout'
import { ToastProvider } from '../components/common/Toast'
import { AuthProvider } from '../features/auth/AuthProvider'
import { ThemeProvider } from '../features/theme/ThemeProvider'
import { LoginPage } from '../features/auth/LoginPage'
import { ProtectedRoute } from '../features/auth/ProtectedRoute'
import { RequirePermission } from '../features/auth/RequirePermission'
import { SignupPage } from '../features/auth/SignupPage'
import { AuditLogsPage } from '../features/audit/AuditLogsPage'
import { ConnectionsPage } from '../features/connections/ConnectionsPage'
import { DashboardPage } from '../features/dashboard/DashboardPage'
import { RolesPage } from '../features/roles/RolesPage'
import { SchemaExplorerPage } from '../features/schema/SchemaExplorerPage'
import { UsersPage } from '../features/users/UsersPage'
import { WorkspaceProvider } from '../features/workspace/WorkspaceProvider'
import Conversations from '../pages/Conversations/Conversations'
import QueryHistory from '../pages/QueryHistory/QueryHistory'
import Workspace from '../pages/Workspace/Workspace'

export function ModuleAApp() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <Routes>
              <Route element={<LoginPage />} path="/login" />
              <Route element={<SignupPage />} path="/signup" />
              <Route element={<ProtectedRoute />}>
                <Route
                  element={
                    <WorkspaceProvider>
                      <AppLayout />
                    </WorkspaceProvider>
                  }
                >
                  <Route element={<Navigate replace to="/workspace" />} index />
                  <Route element={<RequirePermission code="ai:chat" />}>
                    <Route element={<Workspace />} path="/workspace" />
                  </Route>
                  <Route element={<RequirePermission code="conversations:read" />}>
                    <Route element={<Conversations />} path="/conversations" />
                  </Route>
                  <Route element={<RequirePermission code="execution:history" />}>
                    <Route element={<QueryHistory />} path="/history" />
                  </Route>
                  <Route element={<RequirePermission code="users:read" />}>
                    <Route element={<DashboardPage />} path="/dashboard" />
                    <Route element={<UsersPage />} path="/users" />
                  </Route>
                  <Route element={<RequirePermission code="connections:read" />}>
                    <Route element={<ConnectionsPage />} path="/connections" />
                    <Route element={<SchemaExplorerPage />} path="/schema" />
                  </Route>
                  <Route element={<RequirePermission code="audit:read" />}>
                    <Route element={<AuditLogsPage />} path="/audit-logs" />
                  </Route>
                  <Route element={<RequirePermission code="roles:read" />}>
                    <Route element={<RolesPage />} path="/roles" />
                  </Route>
                </Route>
              </Route>
              <Route element={<Navigate replace to="/workspace" />} path="*" />
            </Routes>
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </ThemeProvider>
  )
}
