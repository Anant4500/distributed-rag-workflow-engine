import type { Page, Request } from '@playwright/test'

/** Answers one kind of request, as the server would. `body` can depend on what was sent. */
export async function answer(
  page: Page,
  request: string, // such as "POST /auth/login"
  status: number,
  body: unknown | ((request: Request) => unknown) = '',
) {
  const [method, path] = request.split(' ')
  await page.route(`**/api/v1${path}`, (route) =>
    route.request().method() === method
      ? route.fulfill({
          status,
          contentType: 'application/json',
          body: JSON.stringify(typeof body === 'function' ? body(route.request()) : body),
        })
      : route.fallback(),
  )
}

export const problem = (code: string, detail: string) => ({ code, detail })

const NOW = '2026-12-24T08:00:00Z'

export const session = (email = 'nina@example.com', name = 'Nina', must_confirm_email = false) => ({
  access_token: 'test',
  token_type: 'bearer',
  user: { id: 'u1', email, name, must_confirm_email, created_at: NOW },
})

export const organization = (id: string, name: string, color = 'green', my_role = 'member') => ({
  id,
  name,
  color,
  my_role,
  slug: id,
  created_at: NOW,
})

/** What `GET /ai-info` says in test mode. */
export const TEST_MODE = {
  provider: 'fake',
  model: 'fake',
  second_provider: null,
  second_model: null,
  is_external: false,
  is_free_tier: false,
  searchable_documents: 14,
  excluded_documents: 0,
  commands: ['compare', 'summarize', 'reason'],
}

/** A small text file that is ready. */
export const textFile = (id: string, more: object = {}) => ({
  id,
  filename: `${id}.txt`,
  mime_type: 'text/plain',
  size_bytes: 1740,
  status: 'ready',
  error: null,
  is_outdated: false,
  uploaded_by_name: 'Carol',
  uploaded_by_email: 'carol@example.com',
  external_ai_allowed: false,
  can_manage: true,
  created_at: '2025-12-21T08:00:00Z',
  ...more,
})

/** A visitor without a session. */
export async function visitor(page: Page) {
  await page.route('**/api/**', (route) =>
    route.fulfill({ status: 404, json: problem('not_found', 'Not found.') }),
  )
  await answer(page, 'POST /auth/refresh', 401, problem('invalid_refresh_token', 'Please sign in.'))
}

/** Somebody who is signed in and a member of these organizations. */
export async function signedIn(
  page: Page,
  organizations: ReturnType<typeof organization>[],
  who = session(),
) {
  await visitor(page)
  await answer(page, 'POST /auth/refresh', 200, who)
  await answer(page, 'GET /organizations', 200, organizations)
}

/** How many pixels the page is wider than the screen. It should be none. */
export const tooWide = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
