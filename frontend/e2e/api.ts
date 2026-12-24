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
