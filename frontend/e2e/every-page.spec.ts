import { expect, type Page, test } from '@playwright/test'

import { answer, organization, session, signedIn, tooWide, visitor } from './api.ts'

const NOW = '2026-12-24T08:00:00Z'
const ORG = '/organizations/o1'

/** An organization in which there is something of everything. */
async function wholeApp(page: Page, color: string) {
  await signedIn(page, [organization('o1', 'Acme Corp', color, 'owner'), organization('o2', 'Globex', 'blue')])
  const get = (path: string, body: unknown) => answer(page, `GET ${path}`, 200, body)
  const document = (id: string, more: object = {}) => ({
    id,
    filename: `${id}.txt`,
    mime_type: 'text/plain',
    size_bytes: 1740,
    status: 'ready',
    error: null,
    is_outdated: true,
    uploaded_by_name: 'Nina',
    uploaded_by_email: 'nina@example.com',
    external_ai_allowed: true,
    can_manage: true,
    created_at: NOW,
    ...more,
  })
  const documents = [document('leave'), document('scan', { status: 'failed', error: 'No text was found.', external_ai_allowed: false })]
  await page.route(/\/documents\?/, (route) => route.fulfill({ json: { items: documents, total: 2 } }))
  await get(`${ORG}/documents/leave`, documents[0])
  await get(`${ORG}/documents/leave/status`, {
    status: 'ready', error: null, chunk_count: 3, job_status: 'succeeded', attempts: 1, started_at: NOW, completed_at: NOW,
  })
  await get(`${ORG}/ai-info`, {
    provider: 'gemini', model: 'x', second_provider: 'groq', second_model: 'y', is_external: true, is_free_tier: true,
    searchable_documents: 1, excluded_documents: 1, commands: ['compare', 'summarize', 'reason'],
  })
  const citations = [{ number: 1, document_id: 'leave', filename: 'leave.txt', page_number: 2, snippet: 'Annual leave.' }]
  const message = { created_at: NOW, citations: [], author: null }
  await get(`${ORG}/conversations`, [{ id: 'c1', title: 'Days of leave', created_at: NOW }])
  await get(`${ORG}/conversations/c1/messages`, [
    { ...message, id: 'q1', role: 'user', content: 'How many days?' },
    {
      ...message, id: 'a1', role: 'assistant', content: 'You get **30 days** [1].\n- Germany', citations,
      author: { provider: 'gemini', model: 'gemini-3.5-flash-lite', reused: false, fallback_from: null, check_failed: true },
    },
    { ...message, id: 'q2', role: 'user', content: 'Salary?' },
    { ...message, id: 'a2', role: 'assistant', content: 'I could not find an answer.' },
  ])
  const step = {
    position: 1, tool: 'x', action: 'write', status: 'succeeded', document: null, search: null, passages: 3, part: null, parts: null,
    provider: 'gemini', model: 'gemini-3.5-flash-lite', prompt_tokens: 10, completion_tokens: 5, error: null, created_at: NOW, duration_ms: 1500,
  }
  const run = {
    id: 'r1', type: 'summarize', status: 'succeeded', documents: [{ id: 'leave', filename: 'leave.txt' }], topic: null, error: null,
    created_at: NOW, started_at: NOW, completed_at: NOW,
  }
  await get(`${ORG}/workflow-runs`, [run, { ...run, id: 'r2', status: 'failed' }, { ...run, id: 'r3', status: 'running' }])
  const failed = { ...step, position: 2, status: 'failed' }
  const queued = { ...step, position: 3, status: 'queued' }
  await get(`${ORG}/workflow-runs/r1`, { ...run, steps: [step], sections: [{ heading: 'Leave', text: '30 days [1].' }], citations, notes: ['One part was not read.'] })
  await get(`${ORG}/workflow-runs/r2`, { ...run, id: 'r2', status: 'failed', error: 'It took too long.', steps: [step, failed, queued], sections: [], citations: [], notes: [] })
  await get(`${ORG}/members`, ['Nina', 'Ben'].map((name, i) => ({
    user_id: `u${i + 1}`, name, email: `${name}@example.com`, role: i ? 'member' : 'owner', status: 'active', created_at: NOW,
  })))
  await get(`${ORG}/join-requests`, [{ id: 'j1', name: 'Tom', email: 'tom@example.com', created_at: NOW }])
  const invitation = { email: 'eva@example.com', role: 'member', invited_by_email: null, email_status: 'failed', can_manage: true, expires_at: NOW, created_at: NOW }
  await get(`${ORG}/invitations`, ['open', 'locked', 'expired'].map((state) => ({ ...invitation, id: state, state })))
  await get(`${ORG}/joining`, { organization_code: 'ACME-7K3P-9QXM', is_open: true, can_send_emails: true })
  const outcomes = { answered: 5, not_found: 2, failed: 1 }
  const times = { count: 5, median_ms: 1500, p95_ms: 8300 }
  const stats = {
    questions: 8, outcomes, failures: [{ code: 'model_timeout', count: 1 }], new_answers: times, reused_answers: times,
    reuse: { looked_up: 8, exact: 2, semantic: 1, unavailable: 1 }, backup: { questions: 0, answered: 0 },
  }
  await page.route(/\/analytics\?/, (route) =>
    route.fulfill({
      json: {
        first_day: '2026-12-24', last_day: '2026-12-24', real_ai: stats, test_mode: stats,
        days: [{ day: '2026-12-24', real_ai: outcomes, test_mode: outcomes }],
        models: [{ provider: 'gemini', model: 'gemini-3.5-flash-lite', requests: 9, failed: 1, prompt_tokens: 10, completion_tokens: 5, requests_without_tokens: 0, estimated_cost_usd: 0.01, answers_without_cost: 0 }],
        processing: { succeeded: 2, failed: 1, unfinished: 0, failures: [{ code: 'no_text', count: 1 }], median_seconds: 2, p95_seconds: 3 },
      },
    }),
  )
  await get('/join-requests', [
    { id: 'a', organization_name: 'Harbor Labs', organization_color: 'teal', status: 'waiting', created_at: NOW },
    { id: 'b', organization_name: 'Northwind', organization_color: 'rust', status: 'rejected', created_at: NOW },
  ])
}

async function status(page: Page) {
  await page.route('**/ready', (route) =>
    route.fulfill({
      status: 503,
      json: {
        status: 'not_ready',
        checks: [
          { name: 'postgres', ok: true, latency_ms: 39, error: null },
          { name: 'redis', ok: false, latency_ms: 5000, error: 'TimeoutError' },
        ],
      },
    }),
  )
}

/** Everything on the open page that would be a problem for somebody. */
function problemsOf(page: Page) {
  return page.evaluate(() => {
    const problems: string[] = []
    const isShown = (element: Element) =>
      element.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && !element.closest('[aria-hidden=true]')
    const say = (element: Element) => `<${element.tagName.toLowerCase()}> "${(element.textContent ?? '').trim().slice(0, 40)}"`

    // Everything that can be used has a name for a screen reader.
    for (const element of document.querySelectorAll<HTMLElement>('a, button, input:not([type=hidden]), select, textarea')) {
      if (!isShown(element)) continue
      const labels = [...((element as HTMLInputElement).labels ?? [])].map((label) => label.textContent)
      const by = element.getAttribute('aria-labelledby')?.split(' ').map((id) => document.getElementById(id)?.textContent) ?? []
      const text = element.matches('input, select, textarea') ? '' : element.textContent
      const name = [element.getAttribute('aria-label'), ...by, ...labels, text].join('').trim()
      if (!name) problems.push(`no name: ${element.outerHTML.slice(0, 120)}`)
    }

    // One main heading, and no level is left out.
    const headings = [...document.querySelectorAll('h1, h2, h3, h4')].filter(isShown)
    if (headings.filter((heading) => heading.tagName === 'H1').length !== 1) problems.push('not exactly one h1')
    for (const [index, heading] of headings.entries()) {
      const before = index ? Number(headings[index - 1]!.tagName[1]) : 0
      if (Number(heading.tagName[1]) > before + 1 && index) problems.push(`heading level left out: ${say(heading)}`)
    }
    const ids = [...document.querySelectorAll('[id]')].map((element) => element.id)
    const twice = ids.filter((id, index) => ids.indexOf(id) !== index)
    if (twice.length) problems.push(`ids used twice: ${twice.join()}`)

    // Text can be read. https://www.w3.org/TR/WCAG22/#contrast-minimum
    const canvas = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
    const read = (color: string) => {
      canvas.clearRect(0, 0, 1, 1)
      canvas.fillStyle = color
      canvas.fillRect(0, 0, 1, 1)
      const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data
      return [r!, g!, b!, a! / 255] as const
    }
    const over = (top: readonly number[], below: readonly number[]) =>
      [0, 1, 2].map((i) => top[i]! * top[3]! + below[i]! * (1 - top[3]!)).concat(1)
    const light = (color: readonly number[]) =>
      [0.2126, 0.7152, 0.0722].reduce((sum, share, i) => {
        const part = color[i]! / 255
        return sum + share * (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4)
      }, 0)
    const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    while (texts.nextNode()) {
      const element = texts.currentNode.parentElement!
      if (!texts.currentNode.textContent!.trim() || !isShown(element) || element.closest(':disabled, .sr-only, script, option')) continue
      if (element.closest('label')?.querySelector(':disabled')) continue
      if (element.getBoundingClientRect().width <= 1) continue // only for screen readers
      // The top of the start page lies over the colored area. `colors.spec.ts` checks white on it.
      if (element.closest('header.absolute')) continue
      const layers: (readonly number[])[] = []
      for (let at: Element | null = element; at; at = at.parentElement) layers.unshift(read(getComputedStyle(at).backgroundColor))
      const below = layers.reduce((under, layer) => over(layer, under), [255, 255, 255, 1])
      const style = getComputedStyle(element)
      const [a, b] = [light(over(read(style.color), below)), light(below)].sort((x, y) => y - x)
      const size = parseFloat(style.fontSize)
      const needed = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700) ? 3 : 4.5
      const contrast = (a! + 0.05) / (b! + 0.05)
      if (contrast < needed) problems.push(`contrast ${contrast.toFixed(2)}: ${say(element)}`)
    }
    return [...new Set(problems)]
  })
}

async function check(page: Page, address: string, titles: Set<string>) {
  const messages: string[] = []
  const listen = (text: string) => {
    // A stubbed 401 or 503 is part of the test.
    if (!text.includes('Failed to load resource')) messages.push(text)
  }
  const onConsole = (message: { type: () => string; text: () => string }) =>
    ['error', 'warning'].includes(message.type()) && listen(message.text())
  const onError = (error: Error) => listen(String(error))
  page.on('console', onConsole)
  page.on('pageerror', onError)
  await page.goto('about:blank')
  await page.goto(address)
  await expect(page.locator('h1').filter({ visible: true })).toHaveCount(1)
  await expect(page.getByText('Loading…')).toHaveCount(0)
  await page.waitForTimeout(150) // everything that appears after the first answer
  expect(await problemsOf(page), address).toEqual([])
  expect(await tooWide(page), `${address} is too wide`).toBe(0)
  expect(messages, `messages of the browser at ${address}`).toEqual([])
  const title = await page.title()
  expect(titles, `title of ${address}`).not.toContain(title)
  titles.add(title)
  page.off('console', onConsole)
  page.off('pageerror', onError)
}

test('all pages for visitors', async ({ page }) => {
  await visitor(page)
  await status(page)
  const preview = { organization_name: 'Acme Corp', organization_color: 'ochre', email: 'sara@example.com', role: 'admin', has_account: false, expires_at: NOW }
  await answer(page, 'POST /invitations/look-up', 200, preview)
  await answer(page, 'POST /auth/password/link', 200, { email: 'sara@example.com' })
  const titles = new Set<string>()
  for (const address of ['/', '/login', '/register', '/status', '/nothing', '/invitation#x', '/forgot-password', '/new-password#x', '/confirm-email#x']) {
    await check(page, address, titles)
  }
  // Links that are not complete, with the same title.
  for (const address of ['/invitation', '/new-password', '/confirm-email']) await check(page, address, new Set())
})

// Yellow, orange and light green are the most difficult ones for text.
for (const color of ['berry', 'ochre', 'olive', 'rust']) {
  test(`all pages for people who are signed in, in ${color}`, async ({ page }) => {
    test.setTimeout(45_000)
    await wholeApp(page, color)
    await status(page)
    const titles = new Set<string>()
    const pages = ['', '/chat', '/documents', '/workflows', '/members', '/analytics']
    for (const address of pages) await check(page, `${ORG}${address}`, titles)
    // Parts of a page have the same title as the page.
    for (const part of ['/chat/c1', '/documents/leave', '/workflows/r1', '/workflows/r2', '/members/invite']) {
      await check(page, `${ORG}${part}`, new Set())
    }
    if (color !== 'berry') return
    for (const address of ['/organizations', '/account', '/status', '/nothing']) await check(page, address, titles)
    await answer(page, 'GET /organizations', 200, [])
    await check(page, '/organizations', new Set())
    await answer(page, 'POST /auth/refresh', 200, session('nina@example.com', 'Nina', true))
    for (const address of ['/organizations', '/account', '/confirm-email#x']) await check(page, address, new Set())
  })
}

// What the other roles see differs on these pages.
for (const role of ['member', 'editor']) {
  test(`the pages of an organization for somebody with the role ${role}`, async ({ page }) => {
    await wholeApp(page, 'teal')
    await answer(page, 'GET /organizations', 200, [organization('o1', 'Acme Corp', 'teal', role)])
    for (const part of ['', '/documents', '/documents/leave', '/members']) await check(page, `${ORG}${part}`, new Set())
  })
}

test('every page can be used with the keyboard', async ({ page, isMobile }) => {
  test.skip(isMobile, 'a phone has no keyboard')
  test.setTimeout(45_000)
  await wholeApp(page, 'green')
  await answer(page, 'POST /auth/refresh', 200, session())
  for (const address of [ORG, `${ORG}/chat/c1`, `${ORG}/documents`, `${ORG}/workflows`, `${ORG}/members`, '/organizations', '/account']) {
    await page.goto(address)
    await expect(page.locator('h1').filter({ visible: true })).toHaveCount(1)
    await expect(page.getByText('Loading…')).toHaveCount(0)
    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: 'Skip the menu' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('main')).toBeFocused()
    // Every stop inside the page can be seen, and none is a trap.
    const seen = new Set<string>()
    for (let count = 0; count < 25; count++) {
      await page.keyboard.press('Tab')
      const stop = await page.evaluate(() => {
        const element = document.activeElement as HTMLElement
        if (!element || element === document.body) return null
        const marked = [element, ...(element.parentElement ? [element.parentElement, element.parentElement.parentElement!] : [])]
        const isMarked = marked.some((it) => {
          const styles = [getComputedStyle(it), getComputedStyle(it, '::before')]
          return styles.some((style) => style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) >= 1)
        })
        const { width, height } = element.getBoundingClientRect()
        return { isMarked: isMarked && width > 0 && height > 0, html: element.outerHTML.slice(0, 140) }
      })
      if (!stop) break
      expect(stop.isMarked, `${address}: ${stop.html}`).toBe(true)
      seen.add(stop.html)
    }
    expect(seen.size, address).toBeGreaterThan(2)
  }
})
