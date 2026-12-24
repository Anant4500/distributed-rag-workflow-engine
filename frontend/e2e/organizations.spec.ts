import { expect, type Page, type Request, test } from '@playwright/test'

import { answer, organization, problem, signedIn, tooWide } from './api.ts'

const NOW = '2026-12-24T08:00:00Z'
const request = (id: string, organization_name: string, status: string, organization_color = 'teal') => ({
  id,
  organization_name,
  organization_color,
  status,
  created_at: NOW,
})

const ACME = organization('o1', 'Acme Corp', 'green', 'admin')
const GLOBEX = organization('o2', 'Globex', 'blue', 'member')

async function withOrganizations(page: Page, organizations: object[], requests: object[] = []) {
  await signedIn(page, [])
  await answer(page, 'GET /organizations', 200, () => organizations)
  await answer(page, 'GET /join-requests', 200, () => requests)
  await answer(page, 'GET /organizations/o1/join-requests', 200, [
    { id: 'r', name: 'Tom', email: 'tom@example.com', created_at: NOW },
  ])
}

/** The forms are next to the list on a computer, and behind a button on a phone. */
async function openForm(page: Page, button: string, isMobile: boolean) {
  if (isMobile) await page.getByRole('button', { name: button }).click()
}

test('all organizations, with people who wait', async ({ page }) => {
  await withOrganizations(page, [ACME, GLOBEX], [request('a', 'Harbor Labs', 'waiting'), request('b', 'Northwind', 'rejected')])
  const asked: string[] = []
  page.on('request', (sent) => asked.push(sent.url()))
  await page.goto('/organizations')
  const cards = page.getByRole('list', { name: 'Your organizations' }).getByRole('link')
  await expect(cards).toHaveText([/1 waiting.*Acme Corp.*You are an admin/, /^GGlobexYou are a member$/])
  await expect(cards.first()).toHaveCSS('background-color', 'rgb(29, 107, 72)')
  expect(asked.filter((url) => url.includes('/o2/join-requests'))).toEqual([]) // members may not ask
  await expect(page.getByRole('list', { name: 'Your requests' }).getByRole('listitem')).toHaveText([
    'Harbor LabsWaiting for approvalTake back',
    'NorthwindRejected',
  ])
  await cards.nth(1).click()
  await expect(page).toHaveURL('/organizations/o2')
})

test('asking to join, and taking it back', async ({ page, isMobile }) => {
  const requests: object[] = []
  await withOrganizations(page, [ACME], requests)
  await answer(page, 'POST /join-requests', 404, problem('wrong_organization_code', 'No organization has this ID.'))
  await page.goto('/organizations')
  await openForm(page, 'Join another', isMobile)
  await page.getByLabel('Organization ID').fill('HARB-XXXX-XXXX')
  await page.getByRole('button', { name: 'Ask to join' }).click()
  await expect(page.getByRole('alert')).toHaveText('No organization has this ID.')
  await expect(page.getByLabel('Organization ID')).toHaveValue('HARB-XXXX-XXXX')

  await answer(page, 'POST /join-requests', 201, (sent: Request) => {
    expect(sent.postDataJSON()).toEqual({ organization_code: 'HARB-7K3P-9QXM' })
    requests.push(request('a', 'Harbor Labs', 'waiting'))
    return requests[0]
  })
  await page.getByLabel('Organization ID').fill('HARB-7K3P-9QXM')
  await page.getByRole('button', { name: 'Ask to join' }).click()
  await expect(page.getByRole('status')).toHaveText('You asked to join Harbor Labs. Please wait for the decision.')
  await expect(page.getByLabel('Organization ID')).toHaveValue('')
  if (isMobile) await page.getByRole('button', { name: 'Close' }).click()

  await answer(page, 'DELETE /join-requests/a', 204, () => requests.pop())
  await page.getByRole('button', { name: 'Take back the request for Harbor Labs' }).click()
  await expect(page.getByRole('list', { name: 'Your requests' })).toHaveCount(0)
  await expect(page.getByRole('status')).toHaveCount(0)
})

test('creating an organization', async ({ page, isMobile }) => {
  const organizations: object[] = [ACME]
  await withOrganizations(page, organizations)
  await answer(page, 'POST /organizations', 201, (sent: Request) => {
    const created = organization('o3', sent.postDataJSON().name, 'violet', 'owner')
    organizations.push(created)
    return created
  })
  await page.goto('/organizations')
  await openForm(page, 'Create one', isMobile)
  await page.getByLabel('Name').fill('Harbor Labs')
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  await expect(page).toHaveURL('/organizations/o3')
  await expect(page.locator('[data-color]').first()).toHaveAttribute('data-color', 'violet')
})

test('somebody who has just registered', async ({ page }) => {
  await withOrganizations(page, [])
  await page.goto('/organizations')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Welcome, Nina')
  await expect(page.getByText('You are not in an organization yet.')).toBeVisible()
  await expect(page.getByLabel('Organization ID')).toBeVisible()
  await expect(page.getByLabel('Name')).toBeVisible()
  await expect(page.getByText('Did you get an invitation link?')).toBeVisible()
})

test('waiting for the first organization', async ({ page }) => {
  await page.clock.install()
  const organizations: object[] = []
  const requests = [request('a', 'Acme Corp', 'waiting', 'green'), request('b', 'Northwind', 'rejected')]
  await withOrganizations(page, organizations, requests)
  await page.goto('/organizations')
  await expect(page.getByText('Somebody has to accept you first.')).toBeVisible()
  const card = page.locator('section', { hasText: 'You asked to join Acme Corp' }).last()
  await expect(card).toHaveCSS('background-color', 'rgb(29, 107, 72)')
  await expect(page.getByRole('list', { name: 'Your requests' })).toHaveText('NorthwindRejected')

  // Somebody accepts them, and the open page shows it by itself.
  organizations.push(ACME)
  requests.shift()
  await page.clock.runFor(16_000)
  await expect(page.getByRole('list', { name: 'Your organizations' }).getByRole('link')).toHaveCount(1)
})

test('the organizations fit every screen', async ({ page }) => {
  const long = 'W'.repeat(100)
  const requests = [request('a', long, 'waiting'), request('b', long, 'rejected')]
  for (const organizations of [[], [organization('o1', long, 'green', 'owner'), organization('o2', long)]]) {
    await withOrganizations(page, organizations, requests)
    await page.goto('/organizations')
    await expect(page.getByText('Rejected')).toBeVisible()
    for (const width of [320, 390, 768, 1024, 1280, 1440]) {
      await page.setViewportSize({ width, height: 800 })
      expect(await tooWide(page), `${organizations.length} organizations at ${width} pixels`).toBe(0)
    }
  }
})
