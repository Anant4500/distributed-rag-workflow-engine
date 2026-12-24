import { createBrowserRouter, Navigate } from 'react-router'

import { RequireAuth } from './features/auth/RequireAuth'
import { Frame } from './features/frame/Frame'
import { Page } from './features/frame/Page'
import { RequireOrganization } from './features/organizations/RequireOrganization'
import { AccountPage } from './pages/AccountPage'
import { AnalyticsPage } from './pages/AnalyticsPage'
import { AuthPage } from './pages/AuthPage'
import { ChatPage } from './pages/ChatPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { InvitationPage } from './pages/InvitationPage'
import { MembersPage } from './pages/MembersPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { OrganizationsPage } from './pages/OrganizationsPage'
import { StartPage } from './pages/StartPage'
import { StatusPage } from './pages/StatusPage'
import { WorkflowsPage } from './pages/WorkflowsPage'

export const router = createBrowserRouter([
  { path: '/', element: <StartPage /> },
  // The keys make React reset the form when switching between the two pages.
  { path: '/login', element: <AuthPage key="login" mode="login" /> },
  { path: '/register', element: <AuthPage key="register" mode="register" /> },
  { path: '/invitation', element: <InvitationPage /> },
  {
    element: <Frame />,
    children: [
      {
        path: '/status',
        element: (
          <Page title="Status">
            <StatusPage />
          </Page>
        ),
      },
      {
        element: <RequireAuth />,
        children: [
          {
            path: '/account',
            element: (
              <Page title="Your account">
                <AccountPage />
              </Page>
            ),
          },
          {
            path: '/organizations',
            element: (
              <Page title="Your organizations" phoneTitle="Organizations">
                <OrganizationsPage />
              </Page>
            ),
          },
          {
            path: '/organizations/:organizationId',
            element: <RequireOrganization />,
            children: [
              { index: true, element: <Navigate to="documents" replace /> },
              {
                path: 'documents',
                element: (
                  <Page title="Documents">
                    <DocumentsPage />
                  </Page>
                ),
              },
              {
                path: 'chat/:conversationId?',
                element: (
                  <Page title="Chat">
                    <ChatPage />
                  </Page>
                ),
              },
              {
                path: 'workflows/:runId?',
                element: (
                  <Page title="Workflows">
                    <WorkflowsPage />
                  </Page>
                ),
              },
              {
                path: 'members',
                element: (
                  <Page title="Members">
                    <MembersPage />
                  </Page>
                ),
              },
              {
                path: 'analytics',
                element: (
                  <Page title="Analytics">
                    <AnalyticsPage />
                  </Page>
                ),
              },
            ],
          },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])
