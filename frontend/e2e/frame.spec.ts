import { expect, type Page, test } from '@playwright/test'

import { answer, organization, problem, signedIn, tooWide, visitor } from './api.ts'

const LARKFIELD = organization('o1', 'Larkfield', 'berry', 'owner')
const GLOBEX = organization('o2', 'Globex', 'blue', 'member')
const BERRY = 'rgb(125, 35, 80)'
const BLUE = 'rgb(35, 88, 166)'

const TEST_MODE = {
  provider: 'fake',
  model: 'fake',
  second_provider: null,
  second_model: null,
  is_external: false,
  is_free_tier: false,
  searchable_documents: 14,
  excluded_documents: 0,
  commands: [],
}

async function inTwoOrganizations(page: Page) {
  await signedIn(page, [LARKFIELD, GLOBEX])
  for (const { id } of [LARKFIELD, GLOBEX]) {
    await answer(page, `GET /organizations/${id}/ai-info`, 200, TEST_MODE)
    await answer(page, `GET /organizations/${id}/conversations`, 200, [])
    await answer(page, `GET /organizations/${id}/members`, 200, [])
  }
  const person = { id: 'r1', user_id: 'u2', name: 'Tom', email: 'tom@example.com' }
  await answer(page, 'GET /organizations/o1/join-requests', 200, [
    { ...person, created_at: '2026-12-24T08:00:00Z' },
  ])
}

/** The menu is always open on a computer, and behind a button on a phone. */
async function openMenu(page: Page) {
  await expect(page.getByRole('main')).toBeVisible()
  const button = page.getByRole('button', { name: 'Open the menu' })
  if (await button.isVisible()) await button.click()
}

/** The menu item that is selected. */
const selected = (page: Page, menu: string) =>
  page.getByRole('navigation', { name: menu, exact: true }).locator('[aria-current=page]')

/** On a phone, the menu of a computer is in the page as well, but hidden. */
const visibleText = (page: Page, text: string) => page.getByText(text).filter({ visible: true })

test('the menu has the color of the organization, and leads to its pages', async ({ page }) => {
  await inTwoOrganizations(page)
  await page.goto('/organizations/o1/chat')
  await openMenu(page)
  const menu = page.getByRole('navigation', { name: 'Larkfield', exact: true })
  await expect(menu.getByRole('link')).toHaveText([
    'Overview',
    'Chat',
    'Documents',
    'Workflows',
    'Members1 waiting for approval',
    'Analytics',
  ])
  await expect(selected(page, 'Larkfield')).toHaveText('Chat')
  await expect(selected(page, 'Larkfield')).toHaveCSS('color', BERRY)
  await expect(visibleText(page, 'You are the owner')).toBeVisible()
  await expect(visibleText(page, 'Test mode. Nothing leaves this server.')).toBeVisible()

  await menu.getByRole('link', { name: 'Members' }).click()
  await expect(page).toHaveURL('/organizations/o1/members')
  await expect(page.getByRole('heading', { level: 1, name: 'Members', exact: true })).toBeVisible()
  await openMenu(page)
  await expect(selected(page, 'Larkfield')).toContainText('Members')
})

test('choosing another organization', async ({ page }) => {
  await inTwoOrganizations(page)
  const asked: string[] = []
  page.on('request', (request) => asked.push(new URL(request.url()).pathname))
  await page.goto('/organizations/o1/chat')
  await openMenu(page)
  const all = page.getByRole('navigation', { name: 'Your organizations' })
  await expect(all.getByRole('link', { name: 'Larkfield' })).toHaveAttribute('aria-current', 'true')
  await all.getByRole('link', { name: 'Globex' }).click()
  await expect(page).toHaveURL('/organizations/o2')

  await openMenu(page)
  await expect(visibleText(page, 'You are a member')).toBeVisible()
  await expect(selected(page, 'Globex')).toHaveCSS('color', BLUE)
  // The server refuses both to members, so the page does not even ask.
  await expect(page.getByRole('link', { name: 'Analytics' })).toBeHidden()
  expect(asked).toContain('/api/v1/organizations/o1/join-requests')
  expect(asked).not.toContain('/api/v1/organizations/o2/join-requests')
})

test('says where questions go when an AI is connected', async ({ page }) => {
  await inTwoOrganizations(page)
  await answer(page, 'GET /organizations/o1/ai-info', 200, {
    ...TEST_MODE,
    provider: 'gemini',
    second_provider: 'groq',
    is_external: true,
  })
  await page.goto('/organizations/o1/members')
  await openMenu(page)
  await expect(visibleText(page, 'AI mode. Questions are sent to Google or Groq.')).toBeVisible()
  await expect(visibleText(page, 'Test mode')).toHaveCount(0)
})

test('the menu of a phone', async ({ page, isMobile }) => {
  test.skip(!isMobile, 'a computer always shows the menu')
  await inTwoOrganizations(page)
  await page.goto('/organizations/o1/chat')
  const bar = page.locator('header')
  await expect(bar).toHaveCSS('background-color', BERRY)
  await expect(bar.getByText('Larkfield')).toBeVisible()
  const button = page.getByRole('button', { name: 'Open the menu' })
  const menu = page.getByRole('dialog', { name: 'Menu' })

  await button.click()
  await expect(menu).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(menu).toBeHidden()
  await expect(button).toBeFocused()

  await button.click()
  await page.touchscreen.tap(380, 400) // next to the menu
  await expect(menu).toBeHidden()

  // Also when the link leads to the page that is open already.
  await button.click()
  await menu.getByRole('link', { name: 'Chat' }).click()
  await expect(menu).toBeHidden()

  await button.click()
  await page.goBack()
  await expect(menu).toBeHidden()
})

test('the menu is never grey before it gets its color', async ({ page }) => {
  await inTwoOrganizations(page)
  let sendList = () => {}
  const mayAnswer = new Promise<void>((resolve) => (sendList = resolve))
  await page.route('**/api/v1/organizations', async (route) => {
    await mayAnswer
    await route.fulfill({ json: [LARKFIELD, GLOBEX] })
  })
  await page.goto('/organizations/o1/members')
  await expect(page.getByText('Loading…')).toBeVisible()
  await expect(page.locator('[data-color=slate]')).toHaveCount(0)
  sendList()
  await expect(page.locator('[data-color=berry]').first()).toBeVisible()
})

test('an organization of other people looks like a page that does not exist', async ({ page }) => {
  await inTwoOrganizations(page)
  const asked: string[] = []
  page.on('request', (request) => asked.push(request.url()))
  for (const address of ['/organizations/of-others/members', '/nothing/here']) {
    await page.goto(address)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('This page could not be found')
    await openMenu(page)
    await expect(selected(page, 'General')).toHaveCount(0)
  }
  expect(asked.filter((address) => /api.*of-others/.test(address))).toEqual([])
  await page.goto('/nothing/here')
  await page.getByRole('main').getByRole('link', { name: 'Go to your organizations' }).click()
  await expect(page).toHaveURL('/organizations')
})

test('signing out', async ({ page }) => {
  await inTwoOrganizations(page)
  await answer(page, 'GET /join-requests', 200, [])
  await answer(page, 'POST /auth/logout', 500, problem('internal_error', 'Error.'))
  await page.goto('/organizations')
  await openMenu(page)
  await expect(selected(page, 'General')).toHaveText('Organizations')
  await expect(visibleText(page, 'Signed in as Nina')).toBeVisible()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('alert')).toHaveText('Could not sign out. Please try again.')

  await answer(page, 'POST /auth/logout', 204)
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL('/login')
})

test('the status can be seen without signing in, also while the server does not answer', async ({ page }) => {
  await visitor(page)
  await page.goto('/status')
  await openMenu(page)
  await expect(visibleText(page, 'You are not signed in')).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'General' }).getByRole('link')).toHaveText(['Status'])
  await expect(page.getByRole('link', { name: 'Join or create an organization' })).toBeHidden()

  await page.route('**/auth/refresh', () => {}) // no answer at all
  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: 'Status', exact: true })).toBeVisible()
})

test('a server that is away', async ({ page }) => {
  await inTwoOrganizations(page)
  await answer(page, 'POST /auth/refresh', 502)
  await page.goto('/organizations/o1/members')
  await expect(page.getByRole('alert')).toHaveText('The server cannot be reached.')
  await page.unroute('**/api/v1/auth/refresh')
  await inTwoOrganizations(page)
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Members', exact: true })).toBeVisible()
})

test('many organizations with long names fit on every screen', async ({ page, isMobile }) => {
  const many = Array.from({ length: 20 }, (_, i) => organization(`o${i}`, 'W'.repeat(100), 'teal', 'admin'))
  await signedIn(page, many)
  for (const address of ['/organizations/o19/members', '/organizations/o19/chat', '/account', '/nothing']) {
    await page.goto(address)
    await expect(page.getByRole('main')).toBeVisible()
    for (const width of [320, 390, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: 600 })
      expect(await tooWide(page), `${address} at ${width} pixels`).toBe(0)
    }
  }
  await page.setViewportSize({ width: isMobile ? 390 : 1440, height: 600 })
  await page.goto('/organizations/o19/members')
  await openMenu(page)
  const all = page.getByRole('navigation', { name: 'Your organizations' })
  await expect(all.locator('[aria-current]')).toBeInViewport()
})
