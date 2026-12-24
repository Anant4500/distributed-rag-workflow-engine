import { expect, type Page, test } from '@playwright/test'

import { answer, organization, problem, signedIn, tooWide } from './api.ts'

const NOW = '2026-12-24T08:00:00Z'
const CHAT = '/organizations/o1/chat'
const API = '/organizations/o1/conversations'

const TEST_MODE = {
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
const FREE_AI = { ...TEST_MODE, provider: 'gemini', second_provider: 'groq', is_external: true, is_free_tier: true }

const source = (number: number, snippet: string | null, filename: string | null = 'leave.pdf') => ({
  number,
  snippet,
  filename,
  document_id: 'd1',
  page_number: filename ? number : null,
})

function exchange(id: string, question: string, content: string, citations: object[] = []) {
  const author = { provider: 'gemini', model: 'gemini-3.5-flash-lite', reused: false, fallback_from: null, check_failed: false }
  const message = { created_at: NOW, citations: [], author: null }
  return [
    { ...message, id: `${id}-q`, role: 'user', content: question },
    { ...message, id: `${id}-a`, role: 'assistant', content, citations, author: citations.length ? author : null },
  ]
}

const LEAVE = exchange('m1', 'How many days?', 'You get 30 days [1]. They expire [2][3]. See [9] and <b>this</b>.', [
  source(1, 'Annual leave is 30 days.'),
  source(2, 'Unused days expire.'),
  source(3, null, null),
])
const TRAVEL = exchange('m2', 'Which train?', 'Second class. [1]', [source(1, 'Trains: second class.', 'travel.txt')])
const NOTHING = exchange('m3', 'What is the salary?', 'I could not find an answer to this in the documents I searched.')

async function inChat(page: Page, info: object = TEST_MODE, messages: object[] = [...LEAVE, ...TRAVEL, ...NOTHING]) {
  await signedIn(page, [organization('o1', 'Larkfield', 'berry', 'owner')])
  await answer(page, 'GET /organizations/o1/ai-info', 200, info)
  await answer(page, 'GET /organizations/o1/join-requests', 200, [])
  await answer(page, `GET ${API}`, 200, [
    { id: 'c1', title: 'Days of leave', created_at: NOW },
    { id: 'c2', title: 'Repairs', created_at: NOW },
  ])
  await answer(page, `GET ${API}/c1/messages`, 200, messages)
  await answer(page, `GET ${API}/c2/messages`, 200, TRAVEL)
}

const field = (page: Page) => page.getByLabel('Your question')

/** Next to the chat on a computer, and on top of it on a phone. */
const panel = (page: Page, name: string, isMobile: boolean) =>
  page.getByRole(isMobile ? 'dialog' : 'complementary', { name })

test('asking the first question of a new chat', async ({ page, isMobile }) => {
  await inChat(page)
  let title = ''
  await answer(page, `POST ${API}`, 201, (request: { postDataJSON: () => { title: string } }) => {
    title = request.postDataJSON().title
    return { id: 'c1', title, created_at: NOW }
  })
  let sendAnswer = () => {}
  const mayAnswer = new Promise<void>((resolve) => (sendAnswer = resolve))
  const asked: unknown[] = []
  await page.route(`**/api/v1${API}/c1/messages`, async (route) => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: LEAVE })
    asked.push(route.request().postDataJSON())
    await mayAnswer
    return route.fulfill({ status: 201, json: LEAVE })
  })
  await page.goto(CHAT)
  await expect(page.getByRole('heading', { name: 'What do you want to know?' })).toBeVisible()
  await expect(page.getByText('Searches 14 documents.')).toBeVisible()
  await field(page).fill('How many days?')
  if (isMobile) {
    await page.keyboard.press('Enter') // a new line, as in other apps on a phone
    expect(asked).toHaveLength(0)
    await page.getByRole('button', { name: 'Ask' }).click()
  } else {
    await page.keyboard.press('Shift+Enter')
    expect(asked).toHaveLength(0)
    await page.keyboard.press('Enter')
  }
  await expect(page.getByText('Searching the documents…')).toBeVisible()
  await page.getByRole('button', { name: 'Ask' }).click({ force: true }) // must not ask twice
  sendAnswer()
  await expect(page).toHaveURL(`${CHAT}/c1`)
  await expect(page.getByText('You get 30 days.')).toBeVisible()
  await expect(field(page)).toHaveValue('')
  expect(title).toBe('How many days?')
  expect(asked).toEqual([{ question: 'How many days?' }])
})

test('the numbers in an answer lead to its sources', async ({ page, isMobile }) => {
  await inChat(page)
  await page.goto(`${CHAT}/c1`)
  // The number comes after the full stop. Only real sources are links, and nothing is read as HTML.
  const text = page.getByText('You get 30 days.')
  await expect(text).toHaveText('You get 30 days.1 They expire.2, 3 See [9] and <b>this</b>.')
  const sources = panel(page, 'Sources of this answer', isMobile)
  if (isMobile) await expect(sources).toBeHidden()
  else await expect(sources).toContainText('travel.txt, page 1') // of the newest answer that has some

  await page.getByRole('button', { name: 'Show source 2' }).click()
  await expect(sources).toContainText('leave.pdf, page 1')
  await expect(sources).toContainText('Deleted document')
  await expect(sources).toContainText('This passage is no longer available.')
  await expect(sources.locator(':focus')).toContainText('Unused days expire.')
  if (isMobile) await sources.getByRole('button', { name: 'Close' }).click()

  const chips = page.getByRole('button', { name: /^\d sources?$/ })
  await expect(chips).toHaveText(['3 sources', '1 source'])
  await chips.nth(1).click()
  await expect(sources).toContainText('Trains: second class.')
  if (isMobile) return
  await expect(chips.nth(1)).toHaveAttribute('aria-pressed', 'true')
  await expect(chips.nth(0)).toHaveAttribute('aria-pressed', 'false')
})

test('lists and bold words of an answer', async ({ page }) => {
  const list = '**Leave** in two countries:\n- Germany: **30 days [1]**.\n- UK: 25 days\n1. 2 * 3 ** 4'
  await inChat(page, TEST_MODE, exchange('l1', 'Compare', list, [source(1, 'Annual leave.')]))
  await page.goto(`${CHAT}/c1`)
  const log = page.getByRole('log')
  await expect(log.locator('strong')).toHaveText(['Leave', '30 days'])
  await expect(log.getByText('•')).toHaveCount(2)
  await expect(log.getByText('2 * 3 ** 4')).toBeVisible()
  await expect(log).not.toContainText('**Leave')
})

test('a question that fails can be asked again in the same chat', async ({ page }) => {
  await inChat(page)
  let created = 0
  await answer(page, `POST ${API}`, 201, () => {
    created += 1
    return { id: 'c2', title: 'x', created_at: NOW }
  })
  await answer(page, `POST ${API}/c2/messages`, 503, problem('model_unavailable', 'The AI model is temporarily unavailable. Please try again.'))
  await page.goto(CHAT)
  await field(page).fill('Which train?')
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect(page.getByRole('alert')).toHaveText('The AI model is temporarily unavailable. Please try again.')
  await expect(field(page)).toHaveValue('Which train?')

  await answer(page, `POST ${API}/c2/messages`, 201, TRAVEL)
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect(page).toHaveURL(`${CHAT}/c2`)
  expect(created).toBe(1)
})

test('the list of all chats', async ({ page, isMobile }) => {
  await inChat(page)
  const sent: string[] = []
  await answer(page, `PATCH ${API}/c1`, 200, (request: { postData: () => string }) => {
    sent.push(request.postData())
    return { id: 'c1', title: 'Leave', created_at: NOW }
  })
  await answer(page, `DELETE ${API}/c2`, 204, () => sent.push('deleted'))
  await page.goto(CHAT)
  const list = panel(page, 'All chats', isMobile)
  await expect(list).toBeHidden()
  await page.getByRole('button', { name: 'All chats' }).click()
  await expect(list.getByRole('link')).toHaveText(['Days of leave', 'Repairs'])

  await list.getByText('Days of leave').hover()
  await list.getByRole('button', { name: 'Rename Days of leave' }).click()
  const name = list.getByLabel('New name of the chat')
  await expect(name).toBeFocused()
  await name.press('Escape') // closes only this, and not the list
  await expect(name).toBeHidden()
  await expect(list).toBeVisible()
  await list.getByText('Days of leave').hover()
  await list.getByRole('button', { name: 'Rename Days of leave' }).click()
  await name.fill('Leave')
  await name.press('Enter')
  await expect(name).toBeHidden()

  page.once('dialog', (dialog) => void dialog.accept())
  await list.getByText('Repairs').hover()
  await list.getByRole('button', { name: 'Delete Repairs' }).click()
  await expect.poll(() => sent).toEqual(['{"title":"Leave"}', 'deleted'])

  await list.getByRole('link', { name: 'Days of leave' }).click()
  await expect(page).toHaveURL(`${CHAT}/c1`)
  await expect(list).toBeHidden()
  await page.getByRole('link', { name: 'New chat' }).click()
  await expect(page).toHaveURL(CHAT)
})

test('commands', async ({ page }) => {
  await inChat(page)
  await page.goto(CHAT)
  await field(page).fill('/')
  const options = page.getByRole('option')
  await expect(options).toHaveCount(3)
  await field(page).press('ArrowDown')
  await field(page).press('Enter')
  await expect(field(page)).toHaveValue('/summarize ')
  await expect(options).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Summarize' })).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect(page.getByRole('alert')).toHaveText('Please write a question or topic after /summarize.')

  await field(page).fill('leave in Germany')
  await page.getByRole('button', { name: 'Compare' }).click()
  await expect(field(page)).toHaveValue('/compare leave in Germany')
  await page.getByRole('button', { name: 'Compare' }).click()
  await expect(field(page)).toHaveValue('leave in Germany')
})

test('a warning wherever a question can go to a free AI', async ({ page }) => {
  await inChat(page, FREE_AI)
  await page.goto(CHAT)
  const warning = page.getByText('Do not enter confidential or personal information.')
  await expect(warning).toBeVisible()
  await expect(page.getByText('Google may use your questions')).toBeHidden()
  await page.getByRole('button', { name: 'What they do with it' }).click()
  await expect(page.getByText('Google may use your questions')).toBeVisible()
  await page.goto(`${CHAT}/c1`)
  await expect(page.getByText('You get 30 days.')).toBeVisible()
  await expect(warning).toBeVisible()
})

test('what is not searched', async ({ page }) => {
  await inChat(page, { ...TEST_MODE, searchable_documents: 0, excluded_documents: 2 })
  await page.goto(CHAT)
  await expect(page.getByText('2 are not searched, because external AI is not allowed for them')).toBeVisible()
  await page.getByRole('link', { name: 'Go to the documents' }).click()
  await expect(page).toHaveURL('/organizations/o1/documents')
})

test('a chat that does not exist', async ({ page }) => {
  await inChat(page)
  await page.goto(`${CHAT}/of-somebody-else`)
  await expect(page.getByRole('alert')).toHaveText('Not found.')
})

test('fits every screen, and only the messages scroll', async ({ page }) => {
  const word = 'W'.repeat(300)
  const many = Array.from({ length: 12 }, (_, i) =>
    exchange(
      `x${i}`,
      `Question ${i} ${word}`,
      `Answer ${i} ${word} [1].`,
      [1, 2, 3, 4, 5, 6, 7, 8].map((number) => source(number, `${word}\n\n${word}`, `${word}.pdf`)),
    ),
  ).flat()
  await inChat(page, FREE_AI, many)
  for (const address of [`${CHAT}/c1`, CHAT]) {
    await page.goto(address)
    await expect(field(page)).toBeVisible()
    if (address !== CHAT) await expect(page.getByText('Answer 11')).toBeInViewport() // the newest one
    for (const [width, height] of [[320, 640], [390, 844], [768, 1024], [1024, 700], [1280, 720], [1920, 1080]] as const) {
      await page.setViewportSize({ width, height })
      expect(await tooWide(page), `${address} at ${width} pixels`).toBe(0)
      expect(await page.evaluate(() => document.documentElement.scrollHeight), `height at ${width}`).toBe(height)
      await expect(field(page)).toBeInViewport()
    }
  }
})
