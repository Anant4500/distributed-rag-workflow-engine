import { expect, type Page, test } from '@playwright/test'

import { answer, organization, problem, signedIn, tooWide } from './api.ts'

const LIST = '/organizations/o1/workflows'
const RUNS = '/organizations/o1/workflow-runs'
const NOW = '2025-12-21T10:00:00.000Z'

const AI = {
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

const document = (id: string, more: object = {}) => ({
  id,
  filename: `${id}.txt`,
  mime_type: 'text/plain',
  size_bytes: 1740,
  status: 'ready',
  error: null,
  is_outdated: false,
  uploaded_by_name: 'Carol',
  uploaded_by_email: 'carol@example.com',
  external_ai_allowed: true,
  can_manage: true,
  created_at: NOW,
  ...more,
})

const step = (position: number, action: string, more: object = {}) => ({
  position,
  action,
  tool: 'x',
  status: 'succeeded',
  document: null,
  search: null,
  passages: null,
  part: null,
  parts: null,
  provider: null,
  model: null,
  prompt_tokens: null,
  completion_tokens: null,
  error: null,
  created_at: NOW,
  duration_ms: null,
  ...more,
})

const RUN = {
  id: 'r1',
  type: 'compare',
  status: 'succeeded',
  documents: [
    { id: 'uk', filename: 'uk.txt' },
    { id: 'de', filename: null },
  ],
  topic: 'paid leave',
  error: null,
  created_at: NOW,
  started_at: NOW,
  completed_at: '2025-12-21T10:00:06.340Z',
  steps: [
    step(1, 'read', { document: { id: 'uk', filename: 'uk.txt' }, passages: 3 }),
    step(2, 'write', { provider: 'gemini', model: 'gemini-3.5-flash-lite', duration_ms: 1500, prompt_tokens: 1000, completion_tokens: 234 }),
  ],
  sections: [{ heading: 'Differences', text: 'Document 1 has more days [1].' }],
  citations: [{ number: 1, document_id: 'uk', filename: 'uk.txt', page_number: null, snippet: 'Annual leave. '.repeat(60) }],
  notes: ['Two parts were not read.'],
}

async function withWorkflows(page: Page, { info = {}, runs = [RUN] as object[] } = {}) {
  await signedIn(page, [organization('o1', 'Larkfield', 'berry', 'owner')])
  const items = [
    document('uk'),
    document('de'),
    document('fr'),
    document('it'),
    document('private', { external_ai_allowed: false }),
    document('new', { status: 'processing' }),
  ]
  await page.route(/\/documents\?/, (route) => route.fulfill({ json: { items, total: items.length } }))
  await answer(page, 'GET /organizations/o1/ai-info', 200, { ...AI, ...info })
  await answer(page, 'GET /organizations/o1/join-requests', 200, [])
  await answer(page, `GET ${RUNS}`, 200, () => runs)
  await answer(page, `GET ${RUNS}/r1`, 200, RUN)
}

const start = (page: Page, name: string) => page.getByRole('button', { name })

test('comparing documents', async ({ page }) => {
  await withWorkflows(page)
  await answer(page, 'POST /organizations/o1/workflows/compare/runs', 202, RUN)
  await page.goto(LIST)
  await expect(start(page, 'Start summarizing')).toBeDisabled()
  await page.getByLabel('fr.txt').check()
  await expect(start(page, 'Start summarizing')).toBeEnabled()

  await page.getByRole('button', { name: 'Compare' }).click()
  await expect(page.getByLabel('fr.txt')).toBeChecked() // what was chosen is kept
  await expect(start(page, 'Start comparing')).toBeDisabled()
  await page.getByLabel('fr.txt').uncheck()
  await page.getByLabel('de.txt').check()
  await page.getByLabel('uk.txt').check()
  await expect(page.locator('label', { hasText: 'de.txt' })).toContainText('Document 1')
  await expect(page.locator('label', { hasText: 'uk.txt' })).toContainText('Document 2')
  await page.getByLabel('fr.txt').check()
  await expect(page.getByLabel('it.txt')).toBeDisabled() // at most three
  await page.getByLabel('fr.txt').uncheck()
  await expect(page.getByLabel('new.txt')).toBeDisabled()
  await expect(page.getByText('Not possible: still being processed')).toBeVisible()
  await page.getByLabel('Topic').fill(' paid leave ')
  const sent = page.waitForRequest('**/workflows/compare/runs')
  await start(page, 'Start comparing').click()
  expect((await sent).postDataJSON()).toEqual({ document_ids: ['de', 'uk'], topic: 'paid leave' })
  await expect(page).toHaveURL(`${LIST}/r1`)
})

test('writing a report', async ({ page }) => {
  await withWorkflows(page, { info: { excluded_documents: 1 } })
  await answer(page, 'POST /organizations/o1/workflows/report/runs', 429, problem('limit', 'Two workflows are running already.'))
  await page.goto(LIST)
  await page.getByRole('button', { name: 'Report' }).click()
  await expect(page.getByText('Searches 14 documents. 1 is not searched')).toBeVisible()
  await expect(start(page, 'Write the report')).toBeDisabled()
  await page.getByLabel('Topic').fill('leave')
  await start(page, 'Write the report').click()
  await expect(page.getByRole('alert')).toHaveText('Two workflows are running already.')
  await expect(page.getByLabel('Topic')).toHaveValue('leave')
})

test('an external AI gets only documents that are allowed', async ({ page }) => {
  await withWorkflows(page, { info: { provider: 'gemini', is_external: true, is_free_tier: true } })
  await page.goto(LIST)
  await expect(page.getByLabel('private.txt')).toBeDisabled()
  await expect(page.getByText('Not possible: external AI is not allowed')).toBeVisible()
  await expect(page.getByText('Do not enter confidential or personal information.')).toBeVisible()
})

test('a finished workflow with its steps and sources', async ({ page, isMobile }) => {
  await withWorkflows(page)
  await page.goto(`${LIST}/r1`)
  await expect(page.getByRole('heading', { level: 1, name: 'Comparison', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'uk.txt and a deleted document' })).toBeVisible()
  await expect(page.getByRole('status')).toHaveText('Finished on 21 Dec 2025 in 6.3 seconds')
  await expect(page.getByText('Document 1uk.txt')).toBeVisible()
  await expect(page.getByText('Topicpaid leave')).toBeVisible()
  await expect(page.getByRole('note')).toHaveText(
    'Two parts were not read. Written by Gemini 3.5 Flash-Lite. It can contain mistakes: please compare it with the sources.',
  )
  if (isMobile) await page.getByRole('button', { name: '2 steps' }).click()
  await expect(page.getByText('Read uk.txt')).toBeVisible()
  await expect(page.getByText('3 passages')).toBeVisible()
  await expect(page.getByText('Gemini 3.5 Flash-Lite, 1.5 seconds, 1,234 tokens')).toBeVisible()
  if (isMobile) await page.getByRole('button', { name: 'Close' }).click()

  await page.getByRole('button', { name: 'Show source 1' }).click()
  const place = isMobile ? page.getByRole('dialog', { name: 'Sources' }) : page.getByRole('complementary')
  await expect(place.locator(':focus')).toContainText('uk.txt')
})

test('a workflow that works, and stopping it', async ({ page, isMobile }) => {
  const steps = [step(1, 'plan'), step(2, 'search', { search: 'leave', status: 'running' }), step(3, 'write', { status: 'queued' })]
  const working = { ...RUN, id: 'r2', type: 'report', status: 'running', completed_at: null, sections: [], citations: [], notes: [], steps }
  const runs: object[] = [working]
  await withWorkflows(page, { runs })
  let asked = 0
  await answer(page, `GET ${RUNS}/r2`, 200, () => {
    asked += 1
    return working
  })
  await page.goto(`${LIST}/r2`)
  await expect(page.getByRole('status')).toHaveText('Working on it. You can leave this page, it keeps working.')
  await expect(page.getByRole('listitem').filter({ hasText: 'Search for “leave”' })).toHaveText('Running: Search for “leave”')
  await expect.poll(() => asked).toBeGreaterThan(2) // looks again by itself

  await answer(page, `DELETE ${RUNS}/r2`, 204, () => runs.pop())
  await page.getByRole('button', { name: 'Stop and delete' }).click()
  const dialog = page.getByRole('dialog', { name: 'Stop this workflow?' })
  await dialog.getByRole('button', { name: 'Stop and delete' }).click()
  await expect(page).toHaveURL(LIST)
  await expect(page.getByRole('alert')).toHaveCount(0)
  if (isMobile) await page.getByRole('button', { name: 'Your workflows' }).click()
  await expect(page.getByText('There are none yet.')).toBeVisible()
})

test('a workflow that failed', async ({ page }) => {
  await withWorkflows(page)
  const steps = [step(1, 'plan', { status: 'failed', error: 'x' })]
  await answer(page, `GET ${RUNS}/r3`, 200, { ...RUN, id: 'r3', status: 'failed', error: 'The AI model took too long.', sections: [], citations: [], notes: [], steps })
  await page.goto(`${LIST}/r3`)
  await expect(page.getByRole('status')).toHaveText('Failed on 21 Dec 2025')
  await expect(page.getByRole('alert')).toHaveText('The AI model took too long.')
  await expect(page.getByText('Failed: Suggest what to search for')).toBeVisible()
})

test('the list of all workflows', async ({ page, isMobile }) => {
  await withWorkflows(page, { runs: [RUN, { ...RUN, id: 'r3', type: 'summarize', status: 'failed' }] })
  await page.goto(LIST)
  if (isMobile) await page.getByRole('button', { name: 'Your workflows' }).click()
  const list = page.getByRole('navigation', { name: 'Your workflows' })
  await expect(list.getByRole('link')).toHaveText([
    'Comparison of uk.txt and a deleted document21 Dec 2025',
    'Summary of uk.txt and a deleted documentFailed, 21 Dec 2025',
  ])
  await list.getByRole('link').first().click()
  await expect(page).toHaveURL(`${LIST}/r1`)
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('workflows fit every screen', async ({ page }) => {
  const long = 'W'.repeat(250)
  await withWorkflows(page)
  await answer(page, `GET ${RUNS}/long`, 200, {
    ...RUN,
    topic: long,
    documents: [1, 2, 3].map((id) => ({ id, filename: `${long}.pdf` })),
    sections: [{ heading: long, text: `- ${long} [1].\n${long}` }],
    citations: [{ ...RUN.citations[0], filename: `${long}.pdf`, snippet: long }],
    steps: [step(1, 'search', { search: long })],
  })
  for (const address of [LIST, `${LIST}/long`]) {
    await page.goto(address)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    if (address === LIST) await page.getByRole('button', { name: 'Compare' }).click()
    for (const width of [320, 390, 768, 1024, 1280, 1440]) {
      await page.setViewportSize({ width, height: 800 })
      expect(await tooWide(page), `${address} at ${width} pixels`).toBe(0)
    }
  }
})
