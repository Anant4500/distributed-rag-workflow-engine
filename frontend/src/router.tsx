import { createBrowserRouter, Navigate } from 'react-router'

import { Layout } from './components/Layout'
import { RequireAuth } from './features/auth/RequireAuth'
import { AuthPage } from './pages/AuthPage'
import { MembersPage } from './pages/MembersPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { OrganizationsPage } from './pages/OrganizationsPage'
import { StatusPage } from './pages/StatusPage'

export const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: '/status', element: <StatusPage /> },
      // The keys make React reset the form when switching between the two pages.
      { path: '/login', element: <AuthPage key="login" mode="login" /> },
      { path: '/register', element: <AuthPage key="register" mode="register" /> },
      {
        element: <RequireAuth />,
        children: [
          { index: true, element: <Navigate to="/organizations" replace /> },
          { path: '/organizations', element: <OrganizationsPage /> },
          { path: '/organizations/:organizationId', element: <MembersPage /> },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])
