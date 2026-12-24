import { createBrowserRouter } from 'react-router'

import { RequireAuth } from './features/auth/RequireAuth'
import { Frame } from './features/frame/Frame'
import { RequireOrganization } from './features/organizations/RequireOrganization'
import { AccountPage } from './pages/AccountPage'
import { AnalyticsPage } from './pages/AnalyticsPage'
import { AuthPage } from './pages/AuthPage'
import { ChatPage } from './pages/ChatPage'
import { ConfirmEmailPage } from './pages/ConfirmEmailPage'
import { CrashPage } from './pages/CrashPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { ForgotPasswordPage } from './pages/ForgotPasswordPage'
import { InvitationPage } from './pages/InvitationPage'
import { MembersPage } from './pages/MembersPage'
import { NewPasswordPage } from './pages/NewPasswordPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { OrganizationsPage } from './pages/OrganizationsPage'
import { OverviewPage } from './pages/OverviewPage'
import { StartPage } from './pages/StartPage'
import { StatusPage } from './pages/StatusPage'
import { WorkflowsPage } from './pages/WorkflowsPage'

export const router = createBrowserRouter([
  {
    errorElement: <CrashPage />,
    children: [
      { path: '/', element: <StartPage /> },
      // The keys make React reset the form when switching between the two pages.
      { path: '/login', element: <AuthPage key="login" mode="login" /> },
      { path: '/register', element: <AuthPage key="register" mode="register" /> },
      { path: '/invitation', element: <InvitationPage /> },
      { path: '/forgot-password', element: <ForgotPasswordPage /> },
      { path: '/new-password', element: <NewPasswordPage /> },
      { path: '/confirm-email', element: <ConfirmEmailPage /> },
      {
        element: <Frame />,
        children: [
          { path: '/status', element: <StatusPage /> },
          {
            element: <RequireAuth />,
            children: [
              { path: '/account', element: <AccountPage /> },
              { path: '/organizations', element: <OrganizationsPage /> },
              {
                path: '/organizations/:organizationId',
                element: <RequireOrganization />,
                children: [
                  { index: true, element: <OverviewPage /> },
                  { path: 'documents/:documentId?', element: <DocumentsPage /> },
                  { path: 'chat/:conversationId?', element: <ChatPage /> },
                  { path: 'workflows/:runId?', element: <WorkflowsPage /> },
                  { path: 'members/invite?', element: <MembersPage /> },
                  { path: 'analytics', element: <AnalyticsPage /> },
                ],
              },
            ],
          },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
])
