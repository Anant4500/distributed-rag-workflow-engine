import { expect, type Page, test } from '@playwright/test'

import { answer, organization, problem, session, signedIn, tooWide, visitor } from './api.ts'

const ACME = organization('o1', 'Acme Corp')
const LINK = '/invitation#the-secret'

async function invited(page: Page, more: object = {}) {
  await answer(page, 'POST /invitations/look-up', 200, {
    organization_name: 'Acme Corp',
    organization_color: 'green',
    email: 'sara@example.com',
    role: 'member',
    has_account: false,
    expires_at: '2026-12-30T12:00:00Z',
    ...more,
  })
}

test.describe('signing in', () => {
  test('with email and password', async ({ page }) => {
    await visitor(page)
    await answer(page, 'GET /organizations', 200, [ACME])
    await answer(page, 'POST /auth/login', 200, session())
    await page.goto('/login')
    await page.getByLabel('Email').fill('nina@example.com')
    await page.getByLabel('Password', { exact: true }).fill('a few random words')
    const sent = page.waitForRequest('**/auth/login')
    await page.getByRole('button', { name: 'Sign in' }).click()
    expect((await sent).postDataJSON()).toEqual({ email: 'nina@example.com', password: 'a few random words' })
    await expect(page).toHaveURL('/organizations/o1')
  })

  test('with a wrong password', async ({ page }) => {
    await visitor(page)
    await answer(page, 'POST /auth/login', 401, problem('invalid_credentials', 'Incorrect email or password.'))
    await page.goto('/login')
    await page.getByLabel('Email').fill('nina@example.com')
    const password = page.getByLabel('Password', { exact: true })
    await password.fill('wrong')
    await page.keyboard.press('Enter')
    await expect(page.getByRole('alert')).toHaveText('Incorrect email or password.')
    await expect(page.getByLabel('Email')).toHaveValue('nina@example.com')

    await expect(password).toHaveAttribute('type', 'password')
    await page.getByRole('button', { name: 'Show the password' }).click()
    await expect(password).toHaveAttribute('type', 'text')
    await expect(password).toHaveValue('wrong')
    await page.getByRole('button', { name: 'Hide the password' }).click()
    await expect(password).toHaveAttribute('type', 'password')
  })

  test('returns to the page that somebody wanted to see', async ({ page }) => {
    await visitor(page)
    await answer(page, 'GET /organizations', 200, [ACME])
    await answer(page, 'POST /auth/login', 200, session())
    await page.goto('/organizations/o1/members')
    await expect(page).toHaveURL('/login')
    // Also after a look at the other page.
    await page.getByRole('link', { name: 'Create account' }).click()
    await expect(page.getByRole('heading', { name: 'Create your account' })).toBeAttached()
    await page.getByRole('link', { name: 'Sign in' }).click()
    // Both pages have an email and a password. On a slow computer, the test would fill in the old one.
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeAttached()
    await page.getByLabel('Email').fill('nina@example.com')
    await page.getByLabel('Password', { exact: true }).fill('a few random words')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page).toHaveURL('/organizations/o1/members')
  })
})

test('creating an account', async ({ page }) => {
  await visitor(page)
  await answer(page, 'GET /organizations', 200, [])
  await answer(page, 'GET /join-requests', 200, [])
  await answer(page, 'POST /auth/register', 201, session())
  await page.goto('/register')
  await page.getByLabel('Your name').fill('Nina')
  await page.getByLabel('Email').fill('nina@example.com')
  const password = page.getByLabel('Password', { exact: true })
  await password.fill('too short')
  await page.getByRole('button', { name: 'Create account' }).click()
  expect(await password.evaluate((field: HTMLInputElement) => field.validity.tooShort)).toBe(true)
  await password.fill('a few random words')
  const sent = page.waitForRequest('**/auth/register')
  await page.getByRole('button', { name: 'Create account' }).click()
  expect((await sent).postDataJSON()).toEqual({
    name: 'Nina',
    email: 'nina@example.com',
    password: 'a few random words',
  })
  await expect(page).toHaveURL('/organizations')
})

test.describe('an invitation', () => {
  test('shows the organization in its color and creates an account', async ({ page }) => {
    await visitor(page)
    await invited(page)
    await answer(page, 'GET /organizations', 200, [ACME])
    await answer(page, 'POST /invitations/register', 201, session('sara@example.com', 'Sara'))
    const addresses: string[] = []
    page.on('request', (request) => addresses.push(request.url()))
    await page.goto(LINK)
    await expect(page.getByText('Acme Corp invites you')).toBeVisible()
    await expect(page.getByText('sara@example.com')).toBeVisible()
    await expect(page.getByRole('banner')).toHaveCSS('background-color', 'rgb(29, 107, 72)')

    await page.getByLabel('Your name').fill('Sara')
    await page.getByLabel('Choose a password').fill('a few random words')
    await page.getByLabel('Organization ID').fill('acme-7k3p-9qxm')
    const sent = page.waitForRequest('**/invitations/register')
    await page.getByRole('button', { name: 'Join Acme Corp' }).click()
    expect((await sent).postDataJSON()).toEqual({
      secret: 'the-secret',
      name: 'Sara',
      password: 'a few random words',
      organization_code: 'acme-7k3p-9qxm',
    })
    await expect(page).toHaveURL('/organizations/o1')
    // Every look-up counts for the limit of requests, so there is only one.
    expect(addresses.filter((address) => address.endsWith('/invitations/look-up'))).toHaveLength(1)
    // Addresses end up in the logs of servers, so the secret must never be in one.
    expect(addresses.filter((address) => address.includes('the-secret') && address.includes('/api/'))).toEqual([])
  })

  test('a wrong organization ID, until the link is locked', async ({ page }) => {
    await visitor(page)
    await invited(page)
    await answer(
      page,
      'POST /invitations/register',
      422,
      problem('wrong_organization_code', 'This organization ID is not right. You have 1 try left.'),
    )
    await page.goto(LINK)
    await page.getByLabel('Your name').fill('Sara')
    await page.getByLabel('Choose a password').fill('a few random words')
    const id = page.getByLabel('Organization ID')
    await id.fill('ACME-7K3P-9QXN')
    await page.getByRole('button', { name: 'Join Acme Corp' }).click()
    await expect(page.getByRole('alert')).toHaveText('This organization ID is not right. You have 1 try left.')
    await expect(id).toHaveAttribute('aria-invalid', 'true')
    await expect(id).toHaveAccessibleDescription('This organization ID is not right. You have 1 try left.')
    await expect(page.getByLabel('Your name')).toHaveValue('Sara')

    await answer(page, 'POST /invitations/register', 409, problem('invitation_locked', 'Locked.'))
    await page.getByRole('button', { name: 'Join Acme Corp' }).click()
    await expect(page.getByRole('heading', { name: 'This link is locked' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Join Acme Corp' })).toBeHidden()
  })

  test('for somebody who has an account', async ({ page }) => {
    await visitor(page)
    await invited(page, { has_account: true })
    await answer(page, 'POST /auth/login', 200, session('sara@example.com', 'Sara'))
    await answer(page, 'GET /organizations', 200, [ACME])
    await answer(page, 'POST /invitations/accept', 201, ACME)
    await page.goto(LINK)
    await page.getByRole('button', { name: 'Sign in to continue' }).click()
    await expect(page.getByLabel('Email')).toHaveValue('sara@example.com')
    await page.getByLabel('Password', { exact: true }).fill('a few random words')
    await page.getByRole('button', { name: 'Sign in' }).click()

    // Back at the invitation, where only the ID is missing.
    await expect(page).toHaveURL(LINK)
    await expect(page.getByLabel('Your name')).toBeHidden()
    await page.getByLabel('Organization ID').fill('ACME-7K3P-9QXM')
    await page.getByRole('button', { name: 'Join Acme Corp' }).click()
    await expect(page).toHaveURL('/organizations/o1')
  })

  test('while somebody else is signed in', async ({ page }) => {
    await signedIn(page, [ACME], session('bob@example.com', 'Bob'))
    await invited(page)
    await answer(page, 'POST /auth/logout', 204)
    await page.goto(LINK)
    await expect(page.getByText('You are signed in as bob@example.com.')).toBeVisible()
    await expect(page.getByLabel('Organization ID')).toBeHidden()
    await page.getByRole('button', { name: 'Sign out' }).click()
    await expect(page.getByLabel('Your name')).toBeVisible()
  })

  for (const [code, title] of [
    ['invitation_not_found', 'This link does not work'],
    ['invitation_expired', 'This link has expired'],
    ['invitation_locked', 'This link is locked'],
  ] as const) {
    test(`a link with the problem ${code}`, async ({ page }) => {
      await visitor(page)
      await answer(page, 'POST /invitations/look-up', 409, problem(code, 'From the server.'))
      await page.goto(LINK)
      await expect(page.getByRole('heading', { name: title })).toBeVisible()
      await page.getByRole('link', { name: 'Go to the start page' }).click()
      await expect(page).toHaveURL('/')
    })
  }

  test('a link that is not complete, and a server that has a problem', async ({ page }) => {
    await visitor(page)
    await page.goto('/invitation')
    await expect(page.getByRole('heading', { name: 'This link is not complete' })).toBeVisible()
    await answer(page, 'POST /invitations/look-up', 429, problem('rate_limited', 'Please wait 5 minutes.'))
    await page.goto(LINK)
    await expect(page.getByText('Please wait 5 minutes.')).toBeVisible()
  })
})

test('the pages are never wider than the screen', async ({ page }) => {
  await visitor(page)
  // Names can be up to 100 characters long, without a single space.
  await invited(page, { organization_name: 'W'.repeat(100), email: `${'w'.repeat(64)}@example.com` })
  for (const address of ['/login', '/register', LINK, '/invitation']) {
    await page.goto(address)
    await expect(page.getByRole('main')).toBeVisible()
    for (const width of [320, 390, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: 800 })
      expect(await tooWide(page), `${address} at ${width} pixels`).toBe(0)
    }
  }
})
