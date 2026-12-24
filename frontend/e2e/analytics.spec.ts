import { expect, type Page, test } from '@playwright/test'

import { COLORS } from '../src/colors.ts'
import { answer, organization, problem, signedIn, tooWide } from './api.ts'

const PAGE = '/organizations/o1/analytics'
const NONE = { answered: 0, not_found: 0, failed: 0 }
const NO_TIMES = { count: 0, median_ms: null, p95_ms: null }

const stats = (more: object = {}) => ({
  questions: 0,
  outcomes: NONE,
  failures: [],
  new_answers: NO_TIMES,
  reused_answers: NO_TIMES,
  reuse: { looked_up: 0, exact: 0, semantic: 0, unavailable: 0 },
  backup: { questions: 0, answered: 0 },
  ...more,
})

const model = (more: object = {}) => ({
  provider: 'gemini',
  model: 'gemini-3.5-flash-lite',
  requests: 1371,
  failed: 4,
  prompt_tokens: 578200,
  completion_tokens: null,
  requests_without_tokens: 0,
  estimated_cost_usd: null,
  answers_without_cost: 2,
  ...more,
})

const REAL = stats({
  questions: 40,
  outcomes: { answered: 30, not_found: 8, failed: 2 },
  failures: [{ code: 'model_timeout', count: 2 }],
  new_answers: { count: 20, median_ms: 1500, p95_ms: 8300 },
  reused_answers: { count: 10, median_ms: 20, p95_ms: 40 },
  reuse: { looked_up: 40, exact: 7, semantic: 3, unavailable: 1 },
})

/** The server sends every day of the period. All questions were asked on the second-last one. */
function numbers(days: number, more: object = {}) {
  const day = (index: number) => new Date(Date.UTC(2026, 11, 24 - days + 1 + index)).toISOString().slice(0, 10)
  return {
    first_day: day(0),
    last_day: day(days - 1),
    real_ai: REAL,
    test_mode: stats(),
    days: Array.from({ length: days }, (_, index) => ({
      day: day(index),
      real_ai: index === days - 2 ? REAL.outcomes : NONE,
      test_mode: NONE,
    })),
    models: [model()],
    processing: {
      succeeded: 46,
      failed: 1,
      unfinished: 2,
      failures: [{ code: 'no_text', count: 1 }],
      median_seconds: 2.3,
      p95_seconds: 2.8,
    },
    ...more,
  }
}

async function withNumbers(page: Page, more: object = {}, role = 'owner') {
  await signedIn(page, [organization('o1', 'Larkfield', 'berry', role)])
  await answer(page, 'GET /organizations/o1/join-requests', 200, [])
  await page.route(/\/analytics\?/, (route) => {
    const days = Number(new URL(route.request().url()).searchParams.get('days'))
    return route.fulfill({ json: numbers(days, more) })
  })
}

test('the numbers of a period', async ({ page }) => {
  await withNumbers(page)
  await page.goto(PAGE)
  await expect(page.getByText('25 Nov to 24 Dec')).toBeVisible()
  for (const text of ['40questions', '75%answered', '1.5 stypical answer time', '25%reused answers']) {
    const [value, name] = text.split(/(?<=%|\d|s)(?=[a-z])/)
    await expect(page.locator('dl > div', { hasText: name! }).first()).toContainText(value!)
  }
  await expect(page.getByText('Slowest cases')).toBeVisible()
  await expect(page.getByText('95% of the new answers took at most 8.3 s.')).toBeVisible()
  await expect(page.getByText('The AI model took too long')).toBeVisible()
  await expect(page.getByText('For 1 question, the store of saved answers could not be reached.')).toBeVisible()
  await expect(page.getByText('1,371')).toBeVisible()
  await expect(page.locator('dl > div', { hasText: 'Tokens received' })).toContainText('Not known')
  await expect(page.getByText('No prices are set, so no costs are shown.')).toBeVisible()
  await expect(page.locator('dl > div', { hasText: 'Waiting or running' })).toContainText('2')
  await expect(page.getByText('No text found, for example in a scanned document')).toBeVisible()

  await page.getByRole('button', { name: '7 days' }).filter({ visible: true }).click()
  await expect(page.getByText('18 Dec to 24 Dec')).toBeVisible()
  await expect(page.getByRole('button', { name: '7 days' }).filter({ visible: true })).toHaveAttribute('aria-pressed', 'true')
})

test('the days of the chart with the keyboard, and as a table', async ({ page }) => {
  await withNumbers(page)
  await page.goto(PAGE)
  const chart = page.getByRole('group', { name: /^Questions per day/ })
  await chart.focus() // begins at the last day
  await expect(chart.getByText('No questions')).toBeVisible()
  await page.keyboard.press('ArrowLeft')
  await expect(chart.locator('[aria-live]')).toHaveText('23 Dec30 answered8 nothing found2 failed')
  await page.getByRole('button', { name: 'Show as a table' }).click()
  await expect(page.getByRole('row')).toHaveText(['DayAnsweredNothing foundFailed', '23 Dec3082'])
  await page.getByRole('button', { name: 'Show as a chart' }).click()
  await expect(chart).toBeVisible()
})

test('real AI and test mode are never mixed', async ({ page }) => {
  await withNumbers(page, { real_ai: stats(), test_mode: { ...REAL, questions: 5 }, models: [] })
  await page.goto(PAGE)
  // There are only questions in test mode, so they are shown first.
  await expect(page.getByRole('button', { name: 'Test mode, 5' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByText('it is much faster than real answers')).toBeVisible()
  await expect(page.getByText('No AI model was asked in this period.')).toBeVisible()
  await page.getByRole('button', { name: 'Real AI, 0' }).click()
  await expect(page.getByText('No questions were asked with real AI in this period.')).toBeVisible()
})

test('costs are shown if they are known', async ({ page }) => {
  await withNumbers(page, { models: [model({ estimated_cost_usd: 0.1234 })] })
  await page.goto(PAGE)
  await expect(page.locator('dl > div', { hasText: 'Estimated cost' })).toContainText('$0.1234')
  await expect(page.getByText('Costs are missing where no price was set')).toBeVisible()
})

test('the server refuses members', async ({ page }) => {
  await withNumbers(page, {}, 'member')
  await page.route(/\/analytics\?/, (route) =>
    route.fulfill({ status: 403, json: problem('insufficient_role', 'Only owners and admins can do this.') }),
  )
  await page.goto(PAGE)
  await expect(page.getByRole('alert')).toHaveText('Only owners and admins can do this.')
})

test('the analytics fit every screen', async ({ page }) => {
  await withNumbers(page, { models: [model({ model: 'W'.repeat(100), estimated_cost_usd: 1 })] })
  await page.goto(PAGE)
  for (const days of ['90 days', '30 days']) {
    await page.getByRole('button', { name: days }).filter({ visible: true }).click()
    await expect(page.getByRole('button', { name: days }).filter({ visible: true })).toHaveAttribute('aria-pressed', 'true')
    for (const width of [320, 390, 768, 1024, 1280, 1440]) {
      await page.setViewportSize({ width, height: 800 })
      expect(await tooWide(page), `${days} at ${width} pixels`).toBe(0)
    }
  }
})

// --- Colors -------------------------------------------------------------------------------------

/** What people with the two common kinds of color blindness see (Machado and others, 2009). */
const EYES = {
  all: [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
  'red-blind': [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
  'green-blind': [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
}

/** How different two colors look. The numbers are made for this: https://bottosson.github.io/posts/oklab */
function difference(one: number[], other: number[], eyes: number[][]) {
  const [a, b] = [one, other].map((color) => {
    const light = color.map((value) => {
      const part = value / 255
      return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4
    })
    const [r, g, b] = eyes.map((row) => {
      const seen = row[0]! * light[0]! + row[1]! * light[1]! + row[2]! * light[2]!
      return Math.min(1, Math.max(0, seen))
    }) as [number, number, number]
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return [
      0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
      1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
      0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
    ]
  })
  return 100 * Math.hypot(...a!.map((value, index) => value - b![index]!))
}

test('the parts of a bar can be told apart in every organization', async ({ page }, info) => {
  test.skip(info.project.name === 'phone', 'The colors are the same on a phone.')
  await withNumbers(page)
  await page.goto(PAGE)
  await expect(page.getByText('Nothing found')).toBeVisible()
  for (const color of COLORS) {
    const parts = await page.evaluate((name) => {
      document.querySelector<HTMLElement>('[data-color]')!.dataset.color = name
      const squares = [...document.querySelectorAll<HTMLElement>('section li > span:first-child')].slice(0, 3)
      for (const square of squares) square.style.transition = 'none'
      return squares.map((square) => getComputedStyle(square).backgroundColor.match(/\d+/g)!.map(Number))
    }, color)
    expect(parts).toHaveLength(3)
    for (const [one, other] of [[0, 1], [0, 2], [1, 2]] as const) {
      for (const [who, eyes] of Object.entries(EYES)) {
        const seen = difference(parts[one]!, parts[other]!, eyes)
        expect(seen, `${color}, parts ${one} and ${other}, ${who}`).toBeGreaterThan(who === 'all' ? 15 : 8)
      }
    }
  }
})
