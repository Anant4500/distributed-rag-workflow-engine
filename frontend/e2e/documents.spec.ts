import { expect, type Page, type Request, test } from '@playwright/test'

import { answer, organization, problem, signedIn, tooWide } from './api.ts'

const LIST = '/organizations/o1/documents'

const file = (id: string, more: object = {}) => ({
  id,
  filename: `${id}.txt`,
  mime_type: 'text/plain',
  size_bytes: 1740,
  status: 'ready',
  error: null,
  is_outdated: false,
  uploaded_by_name: 'Carol',
  uploaded_by_email: 'carol@example.com',
  external_ai_allowed: false,
  can_manage: true,
  created_at: '2025-12-21T08:00:00Z',
  ...more,
})
type File = ReturnType<typeof file>

const FILES = [
  file('leave'),
  file('travel', { external_ai_allowed: true }),
  file('scan', { status: 'failed', error: 'No text was found.' }),
  file('old', { is_outdated: true }),
]

/** Answers like the server: a search finds a part of the name, and each page has 20 documents. */
async function withDocuments(page: Page, files: File[] = FILES, role = 'owner') {
  await signedIn(page, [organization('o1', 'Larkfield', 'berry', role)])
  await page.route(/\/documents\?/, (route) => {
    const query = new URL(route.request().url()).searchParams
    const found = files.filter(({ filename }) => filename.includes(query.get('search') ?? ''))
    const offset = Number(query.get('offset'))
    return route.fulfill({ json: { items: found.slice(offset, offset + 20), total: found.length } })
  })
  for (const item of files.slice(0, 5)) {
    await answer(page, `GET ${LIST}/${item.id}`, 200, () => files.find(({ id }) => id === item.id))
    await answer(page, `GET ${LIST}/${item.id}/status`, 200, {
      status: item.status,
      error: item.error,
      chunk_count: 3,
      job_status: 'succeeded',
      attempts: 1,
      started_at: '2026-12-21T10:00:00.000Z',
      completed_at: '2026-12-21T10:00:01.240Z',
    })
  }
}

const rows = (page: Page) => page.getByRole('list', { name: 'Documents' }).getByRole('listitem')

test('one document next to the list, or instead of it on a phone', async ({ page, isMobile }) => {
  await withDocuments(page)
  await page.goto(LIST)
  await expect(rows(page)).toHaveCount(4)
  await expect(rows(page).nth(0)).toContainText('leave.txt')
  await expect(rows(page).nth(0)).toContainText('21 Dec 2025')
  if (!isMobile) await expect(rows(page).nth(1)).toContainText('External AI: Allowed')

  await rows(page).nth(0).getByRole('link').click()
  await expect(page).toHaveURL(`${LIST}/leave`)
  await expect(page.getByRole('heading', { name: 'leave.txt' })).toBeVisible()
  await expect(page.getByText('Plain text, 1.7 KB')).toBeVisible()
  await expect(page.getByRole('definition')).toHaveText(['Ready', '3', '1.2 seconds', '21 Dec 2025', 'Carol'])
  if (isMobile) await expect(rows(page)).toHaveCount(0)
  else await expect(rows(page)).toHaveCount(4)
  await page.getByRole('link', { name: isMobile ? 'Back' : 'Close' }).click()
  await expect(page).toHaveURL(LIST)
  await expect(rows(page)).toHaveCount(4)
})

test('searching by file name', async ({ page }) => {
  const many = Array.from({ length: 25 }, (_, i) => file(`report-${i}`))
  await withDocuments(page, [...many, file('leave')])
  const searches = new Set<string | null>()
  page.on('request', (request) => {
    if (/\/documents\?/.test(request.url())) searches.add(new URL(request.url()).searchParams.get('search'))
  })
  await page.goto(LIST)
  await expect(page.getByText('1 to 20 of 26')).toBeVisible()
  await page.getByRole('button', { name: 'Older' }).click()
  await expect(page.getByText('21 to 26 of 26')).toBeVisible()
  await expect(rows(page)).toHaveCount(6)

  const field = page.getByLabel('Search by file name')
  await field.pressSequentially('leave', { delay: 20 })
  await expect(rows(page)).toHaveText([/leave\.txt/]) // from the first page again
  expect([...searches]).toEqual(['', 'leave']) // not every letter
  await field.fill('nothing')
  await expect(page.getByRole('status')).toHaveText('No file name contains “nothing”.')
  await field.fill('')
  await expect(rows(page)).toHaveCount(20)
})

test('uploading several files', async ({ page }) => {
  const files = [...FILES]
  await withDocuments(page, files)
  let running = 0
  let mostAtOnce = 0
  await page.route(`**/api/v1${LIST}`, async (route) => {
    const name = /filename="(.+?)"/.exec(route.request().postData() ?? '')?.[1] ?? ''
    mostAtOnce = Math.max(mostAtOnce, ++running)
    await new Promise((resolve) => setTimeout(resolve, 100))
    running -= 1
    if (name === 'again.txt') {
      return route.fulfill({ status: 409, json: problem('duplicate_document', 'This file was already uploaded as "leave.txt".') })
    }
    files.unshift(file(name.replace('.txt', '')))
    return route.fulfill({ status: 201, json: files[0] })
  })
  await page.goto(LIST)
  await expect(rows(page)).toHaveCount(4)
  const text = { mimeType: 'text/plain', buffer: Buffer.from('text') }
  await page.getByLabel('Choose files to upload').setInputFiles([
    { name: 'one.txt', ...text },
    { name: 'again.txt', ...text },
    { name: 'photo.png', ...text },
    { name: 'two.txt', ...text },
  ])
  const uploads = page.getByRole('list', { name: 'Uploads' }).getByRole('listitem')
  await expect(uploads).toHaveCount(4)
  await expect(uploads.first()).toHaveText('one.txt Uploading…')
  await expect(uploads).toHaveText([
    'again.txt This file was already uploaded as "leave.txt".',
    'photo.png Only PDF and plain text files (.txt) are possible.',
  ])
  expect(mostAtOnce).toBe(1)
  await expect(rows(page)).toHaveCount(6)
  await page.getByRole('button', { name: 'Hide the message about photo.png' }).click()
  await expect(uploads).toHaveCount(1)
})

test('dropping a file', async ({ page, isMobile }) => {
  test.skip(isMobile, 'nobody drops files on a phone')
  await withDocuments(page)
  await answer(page, `POST ${LIST}`, 201, file('dropped'))
  await page.goto(LIST)
  const data = await page.evaluateHandle(() => {
    const transfer = new DataTransfer()
    transfer.items.add(new File(['text'], 'dropped.txt', { type: 'text/plain' }))
    return transfer
  })
  const sent = page.waitForRequest((request) => request.method() === 'POST' && request.url().endsWith(LIST))
  await page.getByRole('button', { name: 'Drop files here' }).dispatchEvent('drop', { dataTransfer: data })
  expect((await sent).postData()).toContain('dropped.txt')
  // Next to the area for it, the browser must not open the file.
  const isStopped = await page.evaluate((dataTransfer) => {
    const event = new DragEvent('drop', { dataTransfer, bubbles: true, cancelable: true })
    return !document.body.dispatchEvent(event)
  }, data)
  expect(isStopped).toBe(true)
})

test('allowing external AI asks first', async ({ page }) => {
  const files = [file('leave')]
  await withDocuments(page, files)
  const sent: unknown[] = []
  await answer(page, `PUT ${LIST}/leave/external-ai`, 200, (request: Request) => {
    sent.push(request.postDataJSON())
    files[0] = file('leave', { external_ai_allowed: request.postDataJSON().allowed })
    return files[0]
  })
  await page.goto(`${LIST}/leave`)
  const control = page.getByRole('switch', { name: 'Allow external AI' })
  await expect(control).not.toBeChecked()
  await control.click()
  const dialog = page.getByRole('dialog', { name: 'Allow external AI for leave.txt?' })
  await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused()
  await page.keyboard.press('Enter') // nothing happens by accident
  await expect(dialog).toBeHidden()
  await expect(control).not.toBeChecked()
  expect(sent).toEqual([])

  await control.click()
  await dialog.getByRole('button', { name: 'Allow external AI' }).click()
  await expect(dialog).toBeHidden()
  await expect(control).toBeChecked()
  await expect(page.getByText('can be sent to Google or Groq')).toBeVisible()
  await control.click() // less is always possible without a question
  await expect(control).not.toBeChecked()
  expect(sent).toEqual([{ allowed: true }, { allowed: false }])
})

test('members read documents, and add none', async ({ page, isMobile }) => {
  await withDocuments(page, [file('leave', { can_manage: false, is_outdated: true })], 'member')
  await page.goto(LIST)
  await expect(page.getByRole('link', { name: 'leave.txt' })).toBeVisible()
  await expect(page.getByRole('button', { name: /upload|drop|choose/i })).toHaveCount(0)
  if (!isMobile) await expect(page.getByText('Editors, admins and owners add the documents')).toBeVisible()
  await page.goto(`${LIST}/leave`)
  await expect(page.getByRole('button', { name: 'Download' })).toBeVisible()
  await expect(page.getByRole('button', { name: /delete|again|upload/i })).toHaveCount(0)
  await expect(page.getByRole('switch')).toHaveCount(0)
})

test('editors manage documents, but not what external AI may read', async ({ page }) => {
  await withDocuments(page, [file('leave', { is_outdated: true })], 'editor')
  await page.goto(LIST)
  await expect(page.getByRole('button', { name: /upload documents|drop files here/i }).first()).toBeVisible()
  await page.goto(`${LIST}/leave`)
  await expect(page.getByRole('button', { name: 'Delete' })).toBeVisible()
  await expect(page.getByRole('button', { name: /again/ }).first()).toBeVisible()
  await expect(page.getByRole('switch')).toHaveCount(0)
})

test('deleting a document', async ({ page }) => {
  const files = [file('leave'), file('travel')]
  await withDocuments(page, files)
  await answer(page, `DELETE ${LIST}/leave`, 503, problem('storage_unavailable', 'Please try again.'))
  await page.goto(`${LIST}/leave`)
  await page.getByRole('button', { name: 'Delete' }).click()
  const dialog = page.getByRole('dialog', { name: 'Delete leave.txt?' })
  await dialog.getByRole('button', { name: 'Delete' }).click()
  await expect(dialog.getByRole('alert')).toHaveText('Please try again.')
  await answer(page, `DELETE ${LIST}/leave`, 204, () => files.shift())
  await dialog.getByRole('button', { name: 'Delete' }).click()
  await expect(page).toHaveURL(LIST)
  await expect(rows(page)).toHaveText([/travel\.txt/])
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('processing a document again', async ({ page }) => {
  await withDocuments(page)
  const retried: string[] = []
  for (const id of ['scan', 'old']) {
    await answer(page, `POST ${LIST}/${id}/retry`, 202, () => {
      retried.push(id)
      return file(id, { status: 'uploaded' })
    })
  }
  await page.goto(`${LIST}/scan`)
  await page.getByRole('button', { name: 'Try scan.txt again' }).last().click()
  await expect.poll(() => retried).toEqual(['scan'])

  await page.goto(`${LIST}/old`)
  await page.getByRole('button', { name: 'Process old.txt again' }).last().click()
  const dialog = page.getByRole('dialog', { name: 'Process old.txt again?' })
  await expect(dialog).toContainText('This cannot be undone.')
  expect(retried).toEqual(['scan'])
  await dialog.getByRole('button', { name: 'Process again' }).click()
  await expect(dialog).toBeHidden()
  expect(retried).toEqual(['scan', 'old'])
})

test('long names fit on every screen', async ({ page }) => {
  const long = 'W'.repeat(200)
  await withDocuments(page, [
    file('a', { filename: `${long}.pdf`, uploaded_by_name: long, is_outdated: true }),
    file('b', { filename: `${long}.txt`, status: 'failed', error: 'No text was found. '.repeat(8) }),
  ])
  for (const address of [LIST, `${LIST}/a`, `${LIST}/b`]) {
    await page.goto(address)
    await expect(page.getByText('WWWW').filter({ visible: true }).first()).toBeVisible()
    for (const width of [320, 390, 768, 1024, 1280, 1440]) {
      await page.setViewportSize({ width, height: 800 })
      expect(await tooWide(page), `${address} at ${width} pixels`).toBe(0)
    }
  }
})

test('a document that does not exist', async ({ page }) => {
  await withDocuments(page)
  await answer(page, `GET ${LIST}/gone`, 404, problem('document_not_found', 'Document not found.'))
  await page.goto(`${LIST}/gone`)
  await expect(page.getByRole('alert')).toHaveText('Document not found.')
})
