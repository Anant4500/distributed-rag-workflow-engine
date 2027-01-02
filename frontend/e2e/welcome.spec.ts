import { expect, type Page, test } from '@playwright/test'

import { APP_NAME } from '../src/brand.ts'
import { organization, signedIn, tooWide, visitor } from './api.ts'

const HEADLINE = 'Ask your documents. Get answers you can check.'

test('a visitor learns what the app does and can create an account', async ({ page }) => {
  await visitor(page)
  await page.goto('/')
  await expect(page).toHaveTitle(APP_NAME)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(HEADLINE)
  await expect(page.getByText('is a portfolio project')).toHaveText(
    'Evidoc is a portfolio project by Anant Patil, not a commercial service.',
  )
  await page.getByRole('main').getByRole('link', { name: 'Create account' }).first().click()
  await expect(page).toHaveURL('/register')
})

test('a visitor can sign in', async ({ page }) => {
  await visitor(page)
  await page.goto('/')
  await page.getByRole('navigation').getByRole('link', { name: 'Sign in' }).click()
  await expect(page).toHaveURL('/login')
})

test('choosing an organization changes the color and the example', async ({ page }) => {
  await visitor(page)
  await page.goto('/')
  const start = page.getByRole('region', { name: HEADLINE })
  await expect(start).toHaveCSS('background-color', 'rgb(125, 35, 80)')
  await expect(start.getByText('leave-policy-germany.txt')).toBeVisible()

  const acme = start.getByRole('button', { name: 'Acme Corp' })
  await acme.focus()
  await page.keyboard.press('Enter')
  await expect(acme).toHaveAttribute('aria-pressed', 'true')
  await expect(start.getByRole('button', { name: 'Larkfield' })).toHaveAttribute('aria-pressed', 'false')
  await expect(start).toHaveCSS('background-color', 'rgb(29, 107, 72)')
  await expect(start.getByText('How long is the warranty on a probe?')).toBeVisible()
  await expect(start.getByText('leave-policy-germany.txt')).toBeHidden()
})

test('nothing is loaded from another address or refused by the security rules', async ({ page, baseURL }) => {
  await visitor(page)
  const others: string[] = []
  const problems: string[] = []
  page.on('request', (request) => {
    if (!request.url().startsWith(baseURL!)) others.push(request.url())
  })
  page.on('console', (message) => {
    // The browser itself reports the answer to a visitor without a session.
    if (message.type() === 'error' && !message.text().includes('401')) problems.push(message.text())
  })
  page.on('pageerror', (error) => problems.push(error.message))
  await page.goto('/')
  await page.getByRole('button', { name: 'Globex' }).click()
  await page.evaluate(() => document.fonts.ready)
  const fonts = await page.evaluate(() =>
    [...document.fonts].filter((font) => font.status === 'loaded').map((font) => font.family.replaceAll('"', '')),
  )
  expect(new Set(fonts)).toEqual(new Set(['Bricolage Grotesque Variable', 'Onest Variable']))
  expect(others).toEqual([])
  expect(problems).toEqual([])
})

test('the page is never wider than the screen', async ({ page }) => {
  await visitor(page)
  await page.goto('/')
  for (const width of [320, 390, 768, 1024, 1280, 1920]) {
    await page.setViewportSize({ width, height: 800 })
    expect(await tooWide(page), `at ${width} pixels`).toBe(0)
  }
})

test('people who are signed in go straight to their organization', async ({ page }) => {
  await signedIn(page, [organization('o1', 'Acme Corp')])
  await page.goto('/')
  await expect(page).toHaveURL('/organizations/o1')
})

test('a slow server does not keep visitors waiting', async ({ page }) => {
  await page.route('**/api/**', () => {}) // never answers
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(HEADLINE)
  await expect
    .poll(() => page.locator('#root > div').evaluate((element) => getComputedStyle(element).opacity))
    .toBe('1')
})

test('people who are signed in get to their organization once the server is back', async ({ page }) => {
  await page.clock.install()
  await signedIn(page, [organization('o1', 'Acme Corp')])
  let isAway = true
  await page.route('**/api/v1/auth/refresh', (route) => (isAway ? route.fulfill({ status: 502 }) : route.fallback()))
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await page.getByRole('button', { name: 'Globex' }).click()
  await page.clock.runFor(6_000)
  // Trying again in the background changes nothing on the page.
  await expect(page.getByRole('button', { name: 'Globex' })).toHaveAttribute('aria-pressed', 'true')
  isAway = false
  await page.clock.runFor(6_000)
  await expect(page).toHaveURL('/organizations/o1')
})

const start = (page: Page) => page.locator('#root > div').first()

test('new visitors see the page at once, and others do not see it for a moment', async ({ page }) => {
  await signedIn(page, [organization('o1', 'Acme Corp')])
  let answerNow = () => {}
  await page.route('**/api/v1/auth/refresh', async (route) => {
    await new Promise<void>((resolve) => (answerNow = resolve))
    return route.fallback()
  })
  await page.goto('/')
  await expect(start(page)).not.toHaveClass(/appears-late/)
  answerNow()
  await expect(page).toHaveURL('/organizations/o1')
  // Only whether, and not who.
  expect(await page.evaluate(() => ({ ...localStorage }))).toEqual({ 'signed-in-before': 'yes' })

  await page.goto('/')
  await expect(start(page)).toHaveClass(/appears-late/)
  await page.unroute('**/api/v1/auth/refresh')
  await visitor(page) // the session has ended
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect.poll(() => page.evaluate(() => localStorage.length)).toBe(0)
})
