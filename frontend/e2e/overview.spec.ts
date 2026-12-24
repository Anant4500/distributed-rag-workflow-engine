import { expect, type Page, test } from '@playwright/test'

import { answer, organization, signedIn, tooWide } from './api.ts'

const HOME = '/organizations/o1'
const now = new Date().toISOString()

const AI = {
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

const document = (filename: string) => ({
  id: filename,
  filename,
  mime_type: 'text/plain',
  size_bytes: 1740,
  status: 'ready',
  error: null,
  is_outdated: false,
  uploaded_by_name: 'Carol',
  uploaded_by_email: 'carol@example.com',
  external_ai_allowed: false,
  can_manage: true,
  created_at: now,
})

const run = (id: string, status: string, filename: string) => ({
  id,
  status,
  type: 'summarize',
  documents: [{ id: filename, filename }],
  topic: null,
  error: null,
  created_at: now,
  started_at: null,
  completed_at: null,
})

async function overview(page: Page, { role = 'owner', isNew = false, info = {}, name = 'Larkfield' } = {}) {
  await signedIn(page, [organization('o1', name, 'berry', role), organization('o2', 'Globex')])
  const items = isNew ? [] : ['a.txt', 'b.txt', 'c.txt', `${name}.txt`].map(document)
  await page.route(/\/documents\?/, (route) => route.fulfill({ json: { items, total: items.length } }))
  await answer(page, `GET ${HOME}/ai-info`, 200, { ...AI, ...info })
  await answer(page, `GET ${HOME}/joining`, 200, { organization_code: 'LARK-7K3P-9QXM', is_open: true })
  await answer(page, `GET ${HOME}/join-requests`, 200, isNew ? [] : ['Nina', 'Tom', 'Eva', 'Max', name].map((who) => ({
    id: who,
    name: who,
    email: `${who}@example.com`,
    created_at: now,
  })))
  await answer(page, `GET ${HOME}/conversations`, 200, isNew ? [] : [1, 2, 3, 4, 5, 6].map((i) => ({
    id: `c${i}`,
    title: `Chat ${i} ${name}`,
    created_at: now,
  })))
  await answer(page, `GET ${HOME}/workflow-runs`, 200, isNew ? [] : [
    run('r1', 'running', 'a.txt'),
    run('r2', 'failed', 'b.txt'),
    run('r3', 'succeeded', 'c.txt'),
  ])
}

test('what is new in an organization', async ({ page }) => {
  await overview(page)
  await page.goto(HOME)
  await expect(page.getByRole('heading', { name: 'What do you want to know?' })).toBeVisible()
  await expect(page.getByRole('link', { name: /^Chat \d/ })).toHaveCount(5)
  await expect(page.getByRole('link', { name: /^Summary of/ })).toHaveText([
    'Summary of a.txtRunning',
    'Summary of b.txtFailed',
    'Summary of c.txtToday',
  ])
  await expect(page.getByRole('heading', { name: '5 people want to join' })).toBeVisible()
  await expect(page.getByText('and 2 more')).toBeVisible()
  await expect(page.getByText('14ready to be searched')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Accept or reject' })).toHaveAttribute('href', `${HOME}/members`)
  await page.getByRole('link', { name: 'b.txt', exact: true }).click()
  await expect(page).toHaveURL(`${HOME}/documents/b.txt`)
})

test('members see nothing that only owners and admins may do', async ({ page }) => {
  await overview(page, { role: 'member' })
  const asked: string[] = []
  page.on('request', (request) => asked.push(request.url()))
  await page.goto(HOME)
  await expect(page.getByText('14ready to be searched')).toBeVisible()
  await expect(page.getByText('want to join')).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'Invite people' })).toHaveCount(0)
  expect(asked.filter((address) => /join-requests|joining/.test(address))).toEqual([])
})

test('a question is asked once in a new chat', async ({ page }) => {
  await overview(page)
  const asked: unknown[] = []
  let sendAnswer = () => {}
  const mayAnswer = new Promise<void>((resolve) => (sendAnswer = resolve))
  await answer(page, `POST ${HOME}/conversations`, 201, { id: 'new', title: 'x', created_at: now })
  const message = { citations: [], author: null, created_at: now }
  const messages = [
    { ...message, id: 'q', role: 'user', content: 'How many days?' },
    { ...message, id: 'a', role: 'assistant', content: 'I could not find an answer.' },
  ]
  await page.route('**/conversations/new/messages', async (route) => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: messages })
    asked.push(route.request().postDataJSON())
    await mayAnswer
    return route.fulfill({ status: 201, json: messages })
  })
  await page.goto(HOME)
  await page.getByLabel('Your question').fill('How many days?')
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect(page).toHaveURL(`${HOME}/chat`)
  await expect(page.getByText('Searching the documents…')).toBeVisible()
  sendAnswer()
  await expect(page).toHaveURL(`${HOME}/chat/new`)
  await expect(page.getByText('I could not find an answer.')).toBeVisible()
  expect(asked).toEqual([{ question: 'How many days?' }])

  // Neither going back nor loading the page again may ask it a second time.
  await page.goBack()
  await page.reload()
  await expect(page.getByLabel('Your question')).toHaveValue('')
  await page.waitForTimeout(300)
  expect(asked).toHaveLength(1)
})

test('a warning if a question can go to a free AI', async ({ page }) => {
  await overview(page, { info: { provider: 'gemini', is_external: true, is_free_tier: true } })
  await page.goto(HOME)
  await expect(page.getByText('Do not enter confidential or personal information.')).toBeVisible()
})

test('a new organization shows its first steps', async ({ page }) => {
  await overview(page, { isNew: true })
  await page.goto(HOME)
  await expect(page.getByRole('heading', { name: 'Set up Larkfield in three steps' })).toBeVisible()
  await expect(page.getByText('LARK-7K3P-9QXM')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Copy the organization ID' })).toBeVisible()
  await expect(page.getByText('Your other organizations have their own documents')).toBeVisible()
  await answer(page, `POST ${HOME}/documents`, 201, document('first.txt'))
  const sent = page.waitForRequest((request) => request.method() === 'POST' && request.url().endsWith('/documents'))
  await page.getByLabel('Choose files to upload').setInputFiles({ name: 'first.txt', mimeType: 'text/plain', buffer: Buffer.from('text') })
  await sent
  await expect(page).toHaveURL(`${HOME}/documents`)
})

test('the first steps of an editor, who does not invite people', async ({ page }) => {
  await overview(page, { isNew: true, role: 'editor' })
  await page.goto(HOME)
  await expect(page.getByRole('heading', { name: 'Begin in two steps' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Upload your first documents' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Invite your people' })).toHaveCount(0)
  await expect(page.getByText('Your organization ID')).toHaveCount(0)
})

test('members wait for the first documents', async ({ page }) => {
  await overview(page, { isNew: true, role: 'member' })
  await page.goto(HOME)
  await expect(page.getByRole('heading', { name: 'There are no documents yet' })).toBeVisible()
  await expect(page.getByText('Editors, admins and owners add the documents')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Upload your first documents' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /upload|drop|choose/i })).toHaveCount(0)
  await page.getByRole('link', { name: 'See whom you can ask' }).click()
  await expect(page).toHaveURL('/organizations/o1/members')
})

test('the overview fits every screen', async ({ page }) => {
  for (const isNew of [false, true]) {
    await overview(page, { isNew, name: 'W'.repeat(100) })
    await page.goto(HOME)
    await expect(page.getByRole('heading', { level: 2 }).first()).toBeVisible()
    for (const width of [320, 390, 768, 1024, 1280, 1440]) {
      await page.setViewportSize({ width, height: 800 })
      expect(await tooWide(page), `${isNew ? 'first steps' : 'overview'} at ${width} pixels`).toBe(0)
    }
  }
})
