import { expect, test } from '@playwright/test'

import { COLORS } from '../src/colors.ts'
import { visitor } from './api.ts'

/** How well text can be read, from 1 to 21. https://www.w3.org/TR/WCAG22/#dfn-contrast-ratio */
function contrast(one: number[], other: number[]) {
  const [light, dark] = [one, other]
    .map((color) => {
      const [r, g, b] = color.map((value) => {
        const part = value / 255
        return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4
      })
      return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
    })
    .sort((a, b) => b - a)
  return (light! + 0.05) / (dark! + 0.05)
}

test('text is easy to read in the color of every organization', async ({ page }, info) => {
  test.skip(info.project.name === 'phone', 'The colors are the same on a phone.')
  await visitor(page)
  await page.goto('/')
  const seen = new Set<string>()
  for (const color of [...COLORS, 'slate']) {
    const { brand, deep, tint } = await page.evaluate((name) => {
      const area = document.body.appendChild(document.createElement('div'))
      area.dataset.color = name
      const read = (value: string) => {
        area.style.color = value
        return getComputedStyle(area).color.match(/\d+/g)!.map(Number)
      }
      return { brand: read('var(--brand)'), deep: read('var(--brand-deep)'), tint: read('var(--brand-tint)') }
    }, color)
    const white = [255, 255, 255]
    expect(contrast(white, brand), `white on ${color}`).toBeGreaterThan(4.5)
    expect(contrast(white, deep), `white on dark ${color}`).toBeGreaterThan(4.5)
    expect(contrast(brand, tint), `${color} on its light tone`).toBeGreaterThan(4.5)
    seen.add(brand.join())
  }
  expect(seen.size).toBe(COLORS.length + 1) // each one is defined, and none twice
})
