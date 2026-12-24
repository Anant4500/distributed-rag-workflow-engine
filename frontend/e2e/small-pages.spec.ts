import { expect, type Page, type Request, test } from '@playwright/test'

import { answer, organization, problem, signedIn, visitor } from './api.ts'

const READY = {
  status: 'ready',
  checks: [
    { name: 'postgres', ok: true, latency_ms: 38.6, error: null },
    { name: 'redis', ok: true, latency_ms: 33, error: null },
  ],
}

test.describe('the account', () => {
  test('changing the name', async ({ page }) => {
    await signedIn(page, [organization('o1', 'Acme Corp', 'green', 'admin')])
    await answer(page, 'PATCH /users/me', 200, (request: Request) => ({
      id: 'u1',
      email: 'nina@example.com',
      name: request.postDataJSON().name,
      created_at: '2026-12-24T08:00:00Z',
    }))
    await page.goto('/account')
    const name = page.getByLabel('Your name')
    await expect(name).toHaveValue('Nina')
    await name.fill('Nina Vogel')
    await page.getByRole('button', { name: 'Save' }).click()
    await expect(page.getByRole('status')).toHaveText('Your name was saved.')
    await expect(page.getByText('Nina Vogel', { exact: true }).filter({ visible: true })).toBeVisible()
    await name.fill('Nina') // the message was about the text before
    await expect(page.getByRole('status')).toHaveCount(0)
  })

  test('changing the password', async ({ page }) => {
    await signedIn(page, [])
    await answer(page, 'POST /auth/password', 422, problem('wrong_password', 'The current password is not right.'))
    await page.goto('/account')
    const current = page.getByLabel('Current password', { exact: true })
    const next = page.getByLabel('New password', { exact: true })
    await current.fill('wrong')
    await next.fill('a few random words')
    await page.getByRole('button', { name: 'Change password' }).click()
    await expect(page.getByRole('alert')).toHaveText('The current password is not right.')
    await expect(next).toHaveValue('a few random words')

    await answer(page, 'POST /auth/password', 200, (request: Request) => {
      expect(request.postDataJSON()).toEqual({ current_password: 'right', new_password: 'a few random words' })
      return { access_token: 'new', token_type: 'bearer', user: { id: 'u1', email: 'nina@example.com', name: 'Nina' } }
    })
    await current.fill('right')
    await page.getByRole('button', { name: 'Change password' }).click()
    await expect(page.getByRole('status')).toHaveText('Your password was changed.')
    await expect(current).toHaveValue('')
    await expect(next).toHaveValue('')
  })
})

test.describe('the status', () => {
  const heading = (page: Page) => page.getByRole('heading', { level: 2 })

  test('counts the seconds and checks again by itself', async ({ page }) => {
    await page.clock.install()
    await visitor(page)
    let asked = 0
    await page.route('**/ready', (route) => {
      asked += 1
      return route.fulfill({ json: READY })
    })
    await page.goto('/status')
    await expect(heading(page)).toHaveText('Everything works')
    await expect(page.getByRole('listitem').filter({ hasText: 'Database' })).toContainText('39 ms')
    await page.clock.runFor(4_000)
    await expect(page.getByText(/Checked [345] seconds ago/)).toBeVisible()
    await page.clock.runFor(8_000)
    await expect.poll(() => asked).toBe(2)
    await page.getByRole('button', { name: 'Check now' }).filter({ visible: true }).click()
    await expect.poll(() => asked).toBe(3)
  })

  test('a part that does not work, and a server that is away', async ({ page }) => {
    await visitor(page)
    const redis = { name: 'redis', ok: false, latency_ms: 5000, error: 'TimeoutError' }
    await page.route('**/ready', (route) =>
      route.fulfill({ status: 503, json: { status: 'not_ready', checks: [READY.checks[0], redis] } }),
    )
    await page.goto('/status')
    await expect(heading(page)).toHaveText('Something is not working')
    await expect(page.getByRole('listitem').filter({ hasText: 'Redis' })).toContainText('No answer')
    await expect(page.getByRole('main')).not.toContainText('TimeoutError')

    await page.route('**/ready', (route) => route.fulfill({ status: 502, body: '' }))
    await page.getByRole('button', { name: 'Check now' }).filter({ visible: true }).click()
    await expect(heading(page)).toHaveText('The server cannot be reached')
    await expect(page.getByText('It gave no useful answer (HTTP 502).')).toBeVisible()
    await expect(page.getByText('Database')).toHaveCount(0) // the old report means nothing now
  })
})

test('going back from a page that does not exist', async ({ page }) => {
  await signedIn(page, [])
  await answer(page, 'GET /join-requests', 200, [])
  await page.goto('/nothing')
  await expect(page.getByRole('link', { name: 'Go to your organizations' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Go back' })).toHaveCount(0) // nothing to go back to
  await page.getByRole('link', { name: 'Go to your organizations' }).click()
  await page.evaluate(() => {
    window.history.pushState({ idx: 2, key: 'x' }, '', '/nothing')
    window.dispatchEvent(new PopStateEvent('popstate', { state: { idx: 2, key: 'x' } }))
  })
  await page.getByRole('button', { name: 'Go back' }).click()
  await expect(page).toHaveURL('/organizations')
})

test('"Go back" appears although the page itself stays the same', async ({ page }) => {
  await signedIn(page, [])
  await answer(page, 'GET /join-requests', 200, [])
  await page.goto('/nothing')
  await expect(page.getByRole('link', { name: 'Go to your organizations' })).toBeVisible()
  // Away and to a missing page again, before React draws the page in between.
  const between = await page.evaluate(() => {
    document.querySelector<HTMLAnchorElement>('main a[href="/organizations"]')!.click()
    const address = window.location.pathname
    window.history.pushState({ idx: 2, key: 'x' }, '', '/nothing')
    window.dispatchEvent(new PopStateEvent('popstate', { state: { idx: 2, key: 'x' } }))
    return address
  })
  expect(between).toBe('/organizations')
  await expect(page.getByRole('button', { name: 'Go back' })).toBeVisible()
})

test('a mistake in the app shows a page and not technical text', async ({ page }) => {
  await signedIn(page, [organization('o1', 'Acme Corp')])
  await answer(page, 'GET /organizations/o1/members', 200, 'not a list') // the server never does this
  await page.goto('/organizations/o1/members')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('This page has stopped working')
  await expect(page.getByText(/TypeError|is not a function/)).toHaveCount(0)
  await answer(page, 'GET /organizations/o1/members', 200, [])
  await page.getByRole('button', { name: 'Load the page again' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Members', exact: true })).toBeVisible()
})
