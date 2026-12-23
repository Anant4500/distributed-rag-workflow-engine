import { createBrowserRouter, Navigate } from 'react-router'

import { Layout } from './components/Layout'
import { RequireAuth } from './features/auth/RequireAuth'
import { AccountPage } from './pages/AccountPage'
import { AnalyticsPage } from './pages/AnalyticsPage'
import { AuthPage } from './pages/AuthPage'
import { ChatPage } from './pages/ChatPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { HomePage } from './pages/HomePage'
import { InvitationPage } from './pages/InvitationPage'
import { MembersPage } from './pages/MembersPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { OrganizationLayout } from './pages/OrganizationLayout'
import { OrganizationsPage } from './pages/OrganizationsPage'
import { StatusPage } from './pages/StatusPage'
import { WorkflowsPage } from './pages/WorkflowsPage'

export const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: '/status', element: <StatusPage /> },
      // The keys make React reset the form when switching between the two pages.
      { path: '/login', element: <AuthPage key="login" mode="login" /> },
      { path: '/register', element: <AuthPage key="register" mode="register" /> },
      { path: '/invitation', element: <InvitationPage /> },
      {
        element: <RequireAuth />,
        children: [
          { index: true, element: <HomePage /> },
          { path: '/account', element: <AccountPage /> },
          { path: '/organizations', element: <OrganizationsPage /> },
          {
            path: '/organizations/:organizationId',
            element: <OrganizationLayout />,
            children: [
              { index: true, element: <Navigate to="documents" replace /> },
              { path: 'documents', element: <DocumentsPage /> },
              { path: 'chat/:conversationId?', element: <ChatPage /> },
              { path: 'workflows/:runId?', element: <WorkflowsPage /> },
              { path: 'members', element: <MembersPage /> },
              { path: 'analytics', element: <AnalyticsPage /> },
            ],
          },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])
