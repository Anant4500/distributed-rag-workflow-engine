import type { Page } from '@playwright/test'

const json = (status: number, body: unknown) => ({ status, contentType: 'application/json', body: JSON.stringify(body) })

/** A visitor without a session. */
export async function visitor(page: Page) {
  await page.route('**/api/**', (route) =>
    route.fulfill(json(401, { code: 'invalid_refresh_token', message: 'Please sign in.' })),
  )
}

/** Somebody who is signed in and a member of these organizations. */
export async function signedIn(page: Page, organizations: { id: string; name: string }[]) {
  await page.route('**/api/**', (route) => route.fulfill(json(404, { code: 'not_found', message: 'Not found.' })))
  await page.route('**/api/v1/auth/refresh', (route) =>
    route.fulfill(
      json(200, {
        access_token: 'test',
        token_type: 'bearer',
        user: { id: 'u1', email: 'nina@example.com', name: 'Nina', created_at: '2026-12-24T08:00:00Z' },
      }),
    ),
  )
  await page.route('**/api/v1/organizations', (route) =>
    route.fulfill(
      json(200, organizations.map((item) => ({ ...item, slug: item.id, my_role: 'member', created_at: '2026-12-24T08:00:00Z' }))),
    ),
  )
}
