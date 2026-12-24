import { readFileSync } from 'node:fs'

import { expect, type Page, type Request, test } from '@playwright/test'

import { answer, organization, problem, session, signedIn, tooWide, visitor } from './api.ts'

const ACME = organization('o1', 'Acme Corp')
const NEW_LINK = '/new-password#the-secret'
const CONFIRM_LINK = '/confirm-email#the-secret'
const main = (page: Page) => page.getByRole('main')

test.describe('forgot password', () => {
  test('asking for a link', async ({ page }) => {
    await visitor(page)
    const sent: unknown[] = []
    await answer(page, 'POST /auth/password/forgot', 204, (request: Request) => {
      sent.push(request.postDataJSON())
      return ''
    })
    await page.goto('/login')
    await page.getByLabel('Email').fill('nina@example.com')
    await page.getByRole('link', { name: 'Forgot your password?' }).click()
    await expect(page).toHaveURL('/forgot-password')
    await expect(page.getByLabel('Email')).toHaveValue('nina@example.com') // not typed twice
    await page.getByRole('button', { name: 'Send the link' }).click()
    await expect(page.getByRole('heading', { name: 'Look into your mailbox' })).toBeVisible()
    // It must not say that this account exists.
    await expect(page.getByRole('status')).toContainText('If nina@example.com has an account')
    expect(sent).toEqual([{ email: 'nina@example.com' }])

    await page.getByRole('button', { name: 'Use another address' }).click()
    await expect(page.getByLabel('Email')).toBeVisible()
    await page.getByRole('link', { name: 'Sign in' }).click()
    await expect(page).toHaveURL('/login')
  })

  test('too often, or without emails', async ({ page }) => {
    await visitor(page)
    await answer(page, 'POST /auth/password/forgot', 429, problem('too_many_requests', 'Too many emails. Please try again in 40 minutes.'))
    await page.goto('/forgot-password')
    await page.getByLabel('Email').fill('nina@example.com')
    await page.getByRole('button', { name: 'Send the link' }).click()
    await expect(page.getByRole('alert')).toHaveText('Too many emails. Please try again in 40 minutes.')
    await expect(page.getByLabel('Email')).toHaveValue('nina@example.com')
  })

  test('choosing a new password', async ({ page }) => {
    await visitor(page)
    const addresses: string[] = []
    page.on('request', (request) => addresses.push(request.url()))
    await answer(page, 'POST /auth/password/link', 200, { email: 'nina@example.com' })
    await answer(page, 'POST /auth/password/reset', 200, { email: 'nina@example.com' })
    await page.goto(NEW_LINK)
    await expect(main(page)).toContainText('For the account nina@example.com.')
    const password = page.getByLabel('New password', { exact: true })
    await password.fill('too short')
    await page.getByRole('button', { name: 'Save the new password' }).click()
    expect(await password.evaluate((field: HTMLInputElement) => field.validity.tooShort)).toBe(true)
    await password.fill('a few random words')
    const sent = page.waitForRequest('**/auth/password/reset')
    await page.getByRole('button', { name: 'Save the new password' }).click()
    expect((await sent).postDataJSON()).toEqual({ secret: 'the-secret', new_password: 'a few random words' })
    await expect(page.getByRole('heading', { name: 'Your password was changed' })).toBeVisible()

    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page).toHaveURL('/login')
    await expect(page.getByLabel('Email')).toHaveValue('nina@example.com')
    // Every look-up counts for the limit, and addresses end up in logs.
    expect(addresses.filter((address) => address.endsWith('/auth/password/link'))).toHaveLength(1)
    expect(addresses.filter((address) => address.includes('the-secret') && address.includes('/api/'))).toEqual([])
  })

  test('in a browser that is signed in to the same account', async ({ page }) => {
    await signedIn(page, [ACME])
    await answer(page, 'POST /auth/password/link', 200, { email: 'nina@example.com' })
    await answer(page, 'POST /auth/password/reset', 200, { email: 'nina@example.com' })
    await answer(page, 'POST /auth/logout', 204)
    await page.goto(NEW_LINK)
    await page.getByLabel('New password', { exact: true }).fill('a few random words')
    await page.getByRole('button', { name: 'Save the new password' }).click()
    await page.getByRole('button', { name: 'Sign in' }).click()
    // Not back in the app: that session has ended.
    await expect(page).toHaveURL('/login')
    await expect(page.getByLabel('Password', { exact: true })).toBeVisible()
  })

  test('in a browser where somebody else is signed in', async ({ page }) => {
    await signedIn(page, [ACME], session('bob@example.com', 'Bob'))
    await answer(page, 'POST /auth/password/link', 200, { email: 'nina@example.com' })
    await answer(page, 'POST /auth/password/reset', 200, { email: 'nina@example.com' })
    await page.goto(NEW_LINK)
    await page.getByLabel('New password', { exact: true }).fill('a few random words')
    await page.getByRole('button', { name: 'Save the new password' }).click()
    await expect(page.getByRole('status')).toContainText('You are still signed in as bob@example.com.')
    await page.getByRole('button', { name: 'Go on' }).click()
    await expect(page).toHaveURL('/organizations/o1')
  })

  for (const [code, title] of [
    ['link_not_found', 'This link does not work'],
    ['link_expired', 'This link has expired'],
  ] as const) {
    test(`a link with the problem ${code}`, async ({ page }) => {
      await visitor(page)
      await answer(page, 'POST /auth/password/link', 409, problem(code, 'From the server.'))
      await page.goto(NEW_LINK)
      await expect(page.getByRole('heading', { name: title })).toBeVisible()
      await page.getByRole('link', { name: 'Get a new link' }).click()
      await expect(page).toHaveURL('/forgot-password')
    })
  }

  test('a link that expires while the page is open, and one that is not complete', async ({ page }) => {
    await visitor(page)
    await answer(page, 'POST /auth/password/link', 200, { email: 'nina@example.com' })
    await answer(page, 'POST /auth/password/reset', 409, problem('link_expired', 'Expired.'))
    await page.goto(NEW_LINK)
    await page.getByLabel('New password', { exact: true }).fill('a few random words')
    await page.getByRole('button', { name: 'Save the new password' }).click()
    await expect(page.getByRole('heading', { name: 'This link has expired' })).toBeVisible()
    await page.goto('/new-password')
    await expect(page.getByRole('heading', { name: 'This link is not complete' })).toBeVisible()
  })
})

test.describe('confirming an address', () => {
  const unconfirmed = session('nina@example.com', 'Nina', true)
  const { user } = session()

  test('a new account has one more step', async ({ page }) => {
    await signedIn(page, [], unconfirmed)
    await answer(page, 'GET /join-requests', 200, [])
    await answer(page, 'GET /users/me', 200, unconfirmed.user)
    await page.goto('/organizations')
    const notice = page.getByRole('region', { name: 'Confirm your email address' })
    await expect(notice).toContainText('We sent a link to nina@example.com.')
    // The server refuses these until then, so the page does not offer them.
    await expect(page.getByLabel('Organization ID')).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Create', exact: true })).toHaveCount(0)

    await answer(page, 'POST /auth/email/send-link', 429, problem('too_many_requests', 'Please try again in 9 minutes.'))
    await notice.getByRole('button', { name: 'Send the link again' }).click()
    await expect(notice.getByRole('alert')).toHaveText('Please try again in 9 minutes.')
    await answer(page, 'POST /auth/email/send-link', 204)
    await notice.getByRole('button', { name: 'Send the link again' }).click()
    await expect(notice.getByRole('status')).toContainText('A new link is on its way.')

    // Confirmed on the phone meanwhile. This page notices it when somebody comes back to it.
    await answer(page, 'GET /users/me', 200, user)
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')))
    await expect(page.getByLabel('Organization ID')).toBeVisible({ timeout: 12_000 })
    await expect(notice).toHaveCount(0)
  })

  test('with the link', async ({ page }) => {
    await signedIn(page, [], unconfirmed)
    await answer(page, 'GET /join-requests', 200, [])
    const sent: unknown[] = []
    await answer(page, 'POST /auth/email/confirm', 200, (request: Request) => {
      sent.push(request.postDataJSON())
      return user
    })
    await page.goto(CONFIRM_LINK)
    await expect(main(page)).toContainText('You are signed in as nina@example.com.')
    expect(sent).toEqual([]) // nothing happens by only opening a page
    await page.getByRole('button', { name: 'Yes, this is my address' }).click()
    await expect(page.getByRole('heading', { name: 'Your address is confirmed' })).toBeVisible()
    expect(sent).toEqual([{ secret: 'the-secret' }])
    await page.getByRole('button', { name: 'Go on' }).click()
    await expect(page).toHaveURL('/organizations')
    await expect(page.getByLabel('Organization ID')).toBeVisible()
  })

  test('needs the account as well', async ({ page }) => {
    await visitor(page)
    await answer(page, 'POST /auth/login', 200, unconfirmed)
    await page.goto(CONFIRM_LINK)
    await expect(main(page)).toContainText('If you did not create one, just close this page.')
    await page.getByRole('button', { name: 'Sign in to continue' }).click()
    await page.getByLabel('Email').fill('nina@example.com')
    await page.getByLabel('Password', { exact: true }).fill('a few random words')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page).toHaveURL(CONFIRM_LINK)
    await expect(page.getByRole('button', { name: 'Yes, this is my address' })).toBeVisible()
  })

  test('with another account', async ({ page }) => {
    await signedIn(page, [], session('bob@example.com', 'Bob', true))
    await answer(page, 'POST /auth/email/confirm', 403, problem('wrong_account', 'This link belongs to another account.'))
    await answer(page, 'POST /auth/logout', 204)
    await page.goto(CONFIRM_LINK)
    await page.getByRole('button', { name: 'Yes, this is my address' }).click()
    await expect(page.getByRole('alert')).toHaveText('This link belongs to another account.')
    await page.getByRole('button', { name: 'Sign out' }).click()
    await expect(page.getByRole('heading', { name: 'Sign in to confirm it' })).toBeVisible()
  })

  test('an old link', async ({ page }) => {
    await signedIn(page, [], unconfirmed)
    await answer(page, 'GET /users/me', 200, unconfirmed.user)
    await answer(page, 'POST /auth/email/confirm', 409, problem('link_expired', 'Expired.'))
    await page.goto(CONFIRM_LINK)
    await page.getByRole('button', { name: 'Yes, this is my address' }).click()
    await expect(page.getByRole('heading', { name: 'This link has expired' })).toBeVisible()
    await page.getByRole('link', { name: 'Get a new link' }).click()
    await expect(page.getByRole('region', { name: 'Confirm your email address' })).toBeVisible()
  })

  test('is also asked of members, who can go on working', async ({ page }) => {
    await signedIn(page, [ACME], unconfirmed)
    await answer(page, 'GET /join-requests', 200, [])
    await answer(page, 'GET /users/me', 200, unconfirmed.user)
    await page.goto('/organizations')
    await expect(page.getByRole('link', { name: /Acme Corp/ }).last()).toBeVisible()
    await expect(page.getByRole('region', { name: 'Confirm your email address' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Join another' })).toHaveCount(0)
    await expect(page.getByLabel('Organization ID')).toHaveCount(0)
  })
})

test('the pages are never wider than the screen', async ({ page }) => {
  await visitor(page)
  await answer(page, 'POST /auth/password/link', 200, { email: `${'w'.repeat(64)}@example.com` })
  for (const address of ['/forgot-password', NEW_LINK, '/new-password', CONFIRM_LINK]) {
    await page.goto(address)
    await expect(main(page)).toBeVisible()
    for (const width of [320, 390, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: 800 })
      expect(await tooWide(page), `${address} at ${width} pixels`).toBe(0)
    }
  }
})

test('emails have the colors and the name of the website', () => {
  const css = readFileSync('src/index.css', 'utf8')
  const python = readFileSync('../backend/app/services/email_texts.py', 'utf8')
  const inEmails = new Map([...python.matchAll(/(None|Color\.(\w+)): "(#\w{6})"/g)].map(([, , name, color]) => [name?.toLowerCase() ?? 'slate', color]))
  expect(inEmails.size).toBe(9)
  for (const [name, color] of inEmails) {
    expect(css, name).toMatch(new RegExp(`\\[data-color='${name}'\\] \\{\\s*--brand: ${color};`))
  }
  const brand = readFileSync('src/brand.ts', 'utf8').match(/APP_NAME = '(\w+)'/)?.[1]
  expect(python).toContain(`APP_NAME = "${brand}"`)
})
