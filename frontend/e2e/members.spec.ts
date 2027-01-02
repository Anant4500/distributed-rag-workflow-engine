import { expect, type Page, type Request, test } from '@playwright/test'

import { answer, organization, problem, signedIn, tooWide } from './api.ts'

const PAGE = '/organizations/o1/members'
const API = '/organizations/o1'
const NOW = '2025-12-21T10:00:00Z'

const member = (user_id: string, name: string | null, role: string) => ({
  user_id,
  name,
  role,
  email: `${user_id}@example.com`,
  status: 'active',
  created_at: NOW,
})
const invitation = (id: string, state: string, more: object = {}) => ({
  id,
  state,
  email: `${id}@example.com`,
  role: 'member',
  invited_by_email: 'nina@example.com',
  can_manage: true,
  expires_at: '2025-12-30T10:00:00Z',
  created_at: NOW,
  ...more,
})
const waiting = (id: string, name: string) => ({ id, name, email: `${id}@example.com`, created_at: NOW })

/** Nina, who is signed in, has the id "u1". */
async function withMembers(page: Page, role = 'owner', state: { waiting?: object[]; open?: object[]; members?: object[] } = {}) {
  await signedIn(page, [organization('o1', 'Larkfield', 'berry', role), organization('o2', 'Globex')])
  const people = state.members ?? [member('u1', 'Nina', role), member('ben', 'Ben', 'member'), member('old', null, 'admin')]
  await answer(page, `GET ${API}/members`, 200, () => people)
  await answer(page, `GET ${API}/join-requests`, 200, () => state.waiting ?? [])
  await answer(page, `GET ${API}/invitations`, 200, () => state.open ?? [])
  await answer(page, `GET ${API}/joining`, 200, { organization_code: 'LARK-7K3P-9QXM', is_open: true })
}

const row = (page: Page, text: string) =>
  page.getByRole('list', { name: 'Members' }).getByRole('listitem').filter({ hasText: text })

test('accepting and rejecting people', async ({ page }) => {
  const people = [waiting('eva', 'Eva'), waiting('tom', 'Tom'), waiting('max', 'Max')]
  await withMembers(page, 'owner', { waiting: people })
  const decisions: unknown[] = []
  await answer(page, `POST ${API}/join-requests/decide`, 200, (request: Request) => {
    const body = request.postDataJSON()
    decisions.push(body)
    people.splice(0, people.length, ...people.filter(({ id }) => !body.request_ids.includes(id)))
    return { decided: body.request_ids.length }
  })
  await page.goto(PAGE)
  await expect(page.getByRole('heading', { name: '3 people want to join' })).toBeVisible()
  // Nobody is chosen for a start, so that nobody gets in by accident.
  await expect(page.getByRole('button', { name: 'Accept', exact: true })).toBeDisabled()
  await page.getByRole('button', { name: 'Select all' }).click()
  await page.getByRole('checkbox', { name: /Max/ }).uncheck()
  await page.getByRole('button', { name: 'Accept 2 people' }).click()
  await expect(page.getByRole('heading', { name: '1 person wants to join' })).toBeVisible()

  await page.getByRole('checkbox', { name: /Max/ }).check()
  await page.getByRole('button', { name: 'Reject' }).click()
  const dialog = page.getByRole('dialog', { name: 'Reject 1 person?' })
  await expect(dialog).toBeVisible()
  expect(decisions).toHaveLength(1)
  await dialog.getByRole('button', { name: 'Reject' }).click()
  await expect(page.getByText('to join', { exact: false }).filter({ hasText: 'person' })).toHaveCount(0)
  expect(decisions).toEqual([
    { request_ids: ['eva', 'tom'], accept: true },
    { request_ids: ['max'], accept: false },
  ])
})

test('changing a role and removing somebody', async ({ page }) => {
  const members = [member('u1', 'Nina', 'owner'), member('ben', 'Ben', 'member')]
  await withMembers(page, 'owner', { members })
  await answer(page, `PATCH ${API}/members/ben`, 200, (request: Request) => {
    members[1] = member('ben', 'Ben', request.postDataJSON().role)
    return members[1]
  })
  await answer(page, `PATCH ${API}/members/u1`, 409, problem('last_owner', 'An organization needs at least one owner.'))
  await answer(page, `DELETE ${API}/members/ben`, 204, () => members.pop())
  await page.goto(PAGE)
  await expect(page.getByRole('heading', { name: '2 members' })).toBeVisible()
  const role = page.getByLabel('Role of Ben')
  await expect(role).toHaveValue('member')
  await role.selectOption('Admin')
  await expect(role).toHaveValue('admin')
  await page.getByLabel('Role of Nina').selectOption('Member')
  await expect(page.getByRole('alert')).toHaveText('An organization needs at least one owner.')
  await expect(page.getByLabel('Role of Nina')).toHaveValue('owner')

  await page.getByRole('button', { name: 'Remove Ben' }).click()
  await page.getByRole('dialog', { name: 'Remove Ben?' }).getByRole('button', { name: 'Remove' }).click()
  await expect(page.getByRole('heading', { name: '1 member' })).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
})

test('leaving an organization', async ({ page }) => {
  await withMembers(page, 'member')
  await answer(page, 'GET /join-requests', 200, [])
  await page.goto(PAGE)
  await expect(row(page, 'Nina')).toContainText('(you)')
  await row(page, 'Nina').getByRole('button', { name: 'Leave' }).click()
  const seen: string[] = []
  await page.exposeFunction('saw', (text: string) => seen.push(text))
  await page.evaluate(() => {
    const look = () => (window as unknown as { saw: (text: string) => void }).saw(document.querySelector('h1')?.textContent ?? '')
    new MutationObserver(look).observe(document.body, { childList: true, subtree: true })
  })
  await answer(page, `DELETE ${API}/members/u1`, 204)
  await answer(page, 'GET /organizations', 200, [organization('o2', 'Globex')])
  await page.getByRole('dialog', { name: 'Leave Larkfield?' }).getByRole('button', { name: 'Leave' }).click()
  await expect(page).toHaveURL('/organizations')
  expect(seen.filter((text) => text.includes('could not be found'))).toEqual([])
})

test('inviting people', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await withMembers(page)
  const sent: unknown[] = []
  await answer(page, `POST ${API}/invitations`, 201, (request: Request) => {
    sent.push(request.postDataJSON())
    return [
      { email: 'eva@example.com', result: 'invited', secret: 'secret-of-eva' },
      { email: 'tom@example.com', result: 'invited', secret: 'secret-of-tom' },
      { email: 'ben@example.com', result: 'already_member', secret: null },
      { email: 'nobody', result: 'not_an_email', secret: null },
    ]
  })
  await page.goto(PAGE)
  await page.getByRole('link', { name: 'Invite people' }).click()
  await expect(page).toHaveURL(`${PAGE}/invite`)
  await page.getByLabel('Email addresses').fill('eva@example.com, tom@example.com\n\nben@example.com;nobody\neva@example.com')
  await page.getByText('Admin', { exact: true }).last().click()
  await page.getByRole('button', { name: 'Create 4 links' }).click()
  await expect(page.getByRole('heading', { name: '2 new links' })).toBeVisible()
  expect(sent).toEqual([
    { emails: ['eva@example.com', 'tom@example.com', 'ben@example.com', 'nobody'], role: 'admin', send_by_email: false },
  ])
  await expect(page.getByText('“ben@example.com” is a member already.')).toBeVisible()
  await expect(page.getByText('“nobody” is not an email address.')).toBeVisible()
  await expect(page.getByText('LARK-7K3P-9QXM')).toBeVisible()

  await page.getByRole('button', { name: 'Copy the link for tom@example.com' }).click()
  await expect(page.getByRole('list', { name: 'New links' }).getByText('Copied')).toBeAttached()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toMatch(/^http.+\/invitation#secret-of-tom$/)

  // A look at the list does not lose the links.
  await page.goBack()
  await expect(page).toHaveURL(PAGE)
  await page.getByRole('link', { name: 'Invite people' }).click()
  await expect(page.getByRole('heading', { name: '2 new links' })).toBeVisible()
  await page.getByRole('button', { name: 'Done' }).click()
  await expect(page).toHaveURL(PAGE)
  await page.getByRole('link', { name: 'Invite people' }).click()
  await expect(page.getByLabel('Email addresses')).toHaveValue('')
})

test('open invitations', async ({ page }) => {
  const open = [
    invitation('sara', 'open'),
    invitation('omar', 'locked', { role: 'admin', invited_by_email: 'old@example.com' }),
    invitation('lena', 'expired', { can_manage: false }),
  ]
  await withMembers(page, 'admin', { open })
  await answer(page, `POST ${API}/invitations/omar/new-link`, 200, { email: 'omar@example.com', result: 'invited', secret: 'new-secret' })
  await answer(page, `DELETE ${API}/invitations/sara`, 204, () => open.shift())
  await page.goto(PAGE)
  const list = page.getByRole('list', { name: 'Open invitations' }).getByRole('listitem')
  await expect(list).toHaveText([
    'sara@example.comUntil 30 Dec 2025New linkCancel',
    'omar@example.com, as adminInvited by old@example.comLocked, 5 wrong IDsNew linkCancel',
    'lena@example.comExpired',
  ])
  await page.getByRole('button', { name: 'Cancel the invitation of sara@example.com' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel the invitation' }).click()
  await expect(list).toHaveCount(2)
  await page.getByRole('button', { name: 'New link for omar@example.com' }).click()
  await expect(page).toHaveURL(`${PAGE}/invite`)
  await expect(page.getByRole('heading', { name: '1 new link' })).toBeVisible()
  await expect(page.getByText('/invitation#new-secret')).toBeVisible()
})

test('settings of an owner', async ({ page }) => {
  await withMembers(page)
  const sent: unknown[] = []
  await answer(page, `PATCH ${API}/joining`, 200, (request: Request) => {
    sent.push(request.postDataJSON())
    return { organization_code: 'LARK-7K3P-9QXM', is_open: false }
  })
  await answer(page, `POST ${API}/joining/new-code`, 200, () => {
    sent.push('new ID')
    return { organization_code: 'LARK-NEWX-NEWX', is_open: true }
  })
  await answer(page, `PATCH ${API}`, 200, (request: Request) => {
    sent.push(request.postDataJSON())
    return organization('o1', 'Larkfield', request.postDataJSON().color, 'owner')
  })
  await page.goto(PAGE)
  await page.getByRole('switch', { name: 'People without an invitation may ask to join' }).click()
  await expect.poll(() => sent.length).toBe(1)
  await page.getByRole('button', { name: 'Replace the ID' }).click()
  await expect(page.getByRole('dialog')).toContainText('The old one stops working at once.')
  await page.getByRole('dialog').getByRole('button', { name: 'Replace the ID' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)

  await expect(page.getByRole('radio', { name: 'Berry' })).toBeChecked()
  await page.getByTitle('Teal').click()
  await expect(page.getByRole('radio', { name: 'Teal' })).toBeChecked()
  // The whole frame has the new color at once.
  await expect(page.locator('[data-color]').first()).toHaveAttribute('data-color', 'teal')
  expect(sent).toEqual([{ is_open: false }, 'new ID', { color: 'teal' }])
})

test('what admins and members see', async ({ page }) => {
  await withMembers(page, 'admin')
  await page.goto(PAGE)
  await expect(page.getByText('LARK-7K3P-9QXM')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Remove Ben' })).toBeVisible() // members only
  await expect(page.getByRole('button', { name: 'Remove old@example.com' })).toHaveCount(0)
  for (const control of ['combobox', 'switch', 'radio'] as const) {
    await expect(page.getByRole(control)).toHaveCount(0)
  }
  await expect(page.getByRole('button', { name: 'Replace the ID' })).toHaveCount(0)

  await withMembers(page, 'member')
  const asked: string[] = []
  page.on('request', (request) => asked.push(request.url()))
  await page.goto(`${PAGE}/invite`) // not for them, so it is only the list
  await expect(page.getByRole('heading', { name: '3 members' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'What each role can do' })).toBeVisible()
  await expect(page.getByLabel('Email addresses')).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^Remove/ })).toHaveCount(0)
  expect(asked.filter((url) => /joining|join-requests|\/invitations/.test(url))).toEqual([])
})

test('members fit every screen', async ({ page }) => {
  const long = 'W'.repeat(100)
  await withMembers(page, 'owner', {
    members: [member('u1', long, 'owner'), member(long, long, 'member')],
    waiting: [waiting(long, long)],
    open: [invitation(long, 'locked', { role: 'admin', invited_by_email: `${long}@example.com` })],
  })
  for (const address of [PAGE, `${PAGE}/invite`]) {
    await page.goto(address)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    for (const width of [320, 390, 768, 1024, 1280, 1440]) {
      await page.setViewportSize({ width, height: 800 })
      expect(await tooWide(page), `${address} at ${width} pixels`).toBe(0)
    }
  }
})

test.describe('inviting by email', () => {
  test('sends the links, and shows those that did not fit into the daily number', async ({ page }) => {
    const open: object[] = []
    await withMembers(page, 'owner', { open })
    await answer(page, `GET ${API}/joining`, 200, { organization_code: 'LARK-7K3P-9QXM', is_open: true, can_send_emails: true })
    const sent: unknown[] = []
    await answer(page, `POST ${API}/invitations`, 201, (request: Request) => {
      sent.push(request.postDataJSON())
      open.push(invitation('eva', 'open', { email_status: 'queued' }))
      return [
        { email: 'eva@example.com', result: 'invited', secret: null, sent_by_email: true },
        { email: 'tom@example.com', result: 'invited', secret: 'secret-of-tom', sent_by_email: false },
        { email: 'nobody', result: 'not_an_email', secret: null, sent_by_email: false },
      ]
    })
    await page.goto(`${PAGE}/invite`)
    await expect(page.getByRole('button', { name: 'By email' })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.getByText('The ID is not in the email')).toBeVisible()
    await page.getByLabel('Email addresses').fill('eva@example.com\ntom@example.com\nnobody')
    await page.getByRole('button', { name: 'Invite 3 people' }).click()
    expect(sent).toEqual([
      { emails: ['eva@example.com', 'tom@example.com', 'nobody'], role: 'member', send_by_email: true },
    ])
    await expect(page.getByRole('heading', { name: '1 person invited' })).toBeVisible()
    await expect(page.getByRole('list', { name: 'Invited by email' })).toHaveText('eva@example.com')
    await expect(page.getByRole('heading', { name: 'No more emails today' })).toBeVisible()
    await expect(page.getByRole('list', { name: 'New links' })).toContainText('secret-of-tom')
    await expect(page.getByText('“nobody” is not an email address.')).toBeVisible()
    await expect(page.getByText('LARK-7K3P-9QXM').last()).toBeVisible()
  })

  test('is a choice', async ({ page }) => {
    await withMembers(page)
    await answer(page, `GET ${API}/joining`, 200, { organization_code: 'LARK-7K3P-9QXM', is_open: true, can_send_emails: true })
    await answer(page, `POST ${API}/invitations`, 201, [])
    await page.goto(`${PAGE}/invite`)
    await page.getByRole('button', { name: 'I send it myself' }).click()
    await expect(page.getByText('The ID is not in the email')).toBeHidden()
    await page.getByLabel('Email addresses').fill('eva@example.com')
    const sent = page.waitForRequest(`**/api/v1${API}/invitations`)
    await page.getByRole('button', { name: 'Create the link' }).click()
    expect((await sent).postDataJSON().send_by_email).toBe(false)
  })

  test('is not offered if the app cannot send emails', async ({ page }) => {
    await withMembers(page, 'owner', { open: [invitation('eva', 'open')] })
    await page.goto(PAGE)
    await expect(page.getByRole('button', { name: 'New link for eva@example.com' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Send an email to eva@example.com' })).toHaveCount(0)
    await page.goto(`${PAGE}/invite`)
    await expect(page.getByLabel('Email addresses')).toBeVisible()
    await expect(page.getByRole('button', { name: 'By email' })).toHaveCount(0)
  })

  test('the list says what became of each email', async ({ page }) => {
    const open = [
      invitation('eva', 'open', { email_status: 'queued' }),
      invitation('tom', 'open', { email_status: 'sent' }),
      invitation('max', 'open', { email_status: 'failed' }),
      invitation('kim', 'open', { email_status: null }),
    ]
    await withMembers(page, 'owner', { open })
    await answer(page, `GET ${API}/joining`, 200, { organization_code: 'LARK-7K3P-9QXM', is_open: true, can_send_emails: true })
    await page.goto(PAGE)
    const line = (id: string) =>
      page.getByRole('list', { name: 'Open invitations' }).getByRole('listitem').filter({ hasText: `${id}@example.com` })
    await expect(line('eva')).toContainText('Email on its way')
    await expect(line('eva').getByRole('button', { name: /Send an email/ })).toHaveCount(0)
    await expect(line('tom')).toContainText('Sent, until 30 Dec')
    await expect(line('max')).toContainText('Email failed')
    await expect(line('kim')).toContainText('Until 30 Dec')

    // The page looks again by itself.
    open[0] = invitation('eva', 'open', { email_status: 'sent' })
    await expect(line('eva')).toContainText('Sent, until', { timeout: 8000 })

    await answer(page, `POST ${API}/invitations/max/send`, 200, () => {
      open[2] = invitation('max', 'open', { email_status: 'queued' })
      return { email: 'max@example.com', result: 'invited', secret: null, sent_by_email: true }
    })
    await line('max').getByRole('button', { name: 'Send an email to max@example.com' }).click()
    await expect(line('max')).toContainText('Email on its way')

    await answer(page, `POST ${API}/invitations/kim/send`, 409, problem('too_many_emails', 'Please copy a new link instead.'))
    await line('kim').getByRole('button', { name: 'Send an email to kim@example.com' }).click()
    await expect(page.getByRole('alert')).toHaveText('Please copy a new link instead.')
  })

  test('people who ask to join have confirmed their address', async ({ page }) => {
    await withMembers(page, 'owner', { waiting: [waiting('eva', 'Eva')] })
    await page.goto(PAGE)
    // Without emails, nobody can prove an address. Then the page must not say that they did.
    await expect(page.getByText('The app cannot check who an email address belongs to')).toBeVisible()
    await answer(page, `GET ${API}/joining`, 200, { organization_code: 'LARK-7K3P-9QXM', is_open: true, can_send_emails: true })
    await page.reload()
    await expect(page.getByText('have confirmed their email address')).toBeVisible()
    await expect(page.getByText('The app cannot check')).toHaveCount(0)
  })
})

test.describe('editors', () => {
  const people = () => [member('u1', 'Nina', 'owner'), member('ben', 'Ben', 'member'), member('eva', 'Eva', 'editor'), member('ada', 'Ada', 'admin')]

  test('are chosen by an owner', async ({ page }) => {
    const members = people()
    await withMembers(page, 'owner', { members })
    const sent: unknown[] = []
    await answer(page, `PATCH ${API}/members/ben`, 200, (request: Request) => {
      sent.push(request.postDataJSON())
      members[1] = member('ben', 'Ben', request.postDataJSON().role)
      return members[1]
    })
    await page.goto(PAGE)
    const role = page.getByLabel('Role of Ben')
    await expect(role.locator('option')).toHaveText(['Owner', 'Admin', 'Editor', 'Member'])
    await role.selectOption('Editor')
    await expect(role).toHaveValue('editor')
    expect(sent).toEqual([{ role: 'editor' }])

    await answer(page, `POST ${API}/invitations`, 201, [])
    await page.goto(`${PAGE}/invite`)
    await page.getByText('Editor', { exact: true }).last().click()
    await page.getByLabel('Email addresses').fill('kim@example.com')
    const invited = page.waitForRequest((request) => request.method() === 'POST' && request.url().endsWith('/invitations'))
    await page.getByRole('button', { name: 'Create the link' }).click()
    expect((await invited).postDataJSON().role).toBe('editor')
  })

  test('are not chosen by an admin, who may still remove them', async ({ page }) => {
    const members = people().map((person) => (person.user_id === 'u1' ? member('u1', 'Nina', 'admin') : person))
    await withMembers(page, 'admin', { members })
    await page.goto(PAGE)
    await expect(row(page, 'Eva')).toContainText('Editor')
    await expect(page.getByRole('combobox')).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Remove Eva' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Remove Ada' })).toHaveCount(0)
    await page.goto(`${PAGE}/invite`)
    await expect(page.getByLabel('Email addresses')).toBeVisible()
    await expect(page.getByRole('radio')).toHaveCount(0) // admins invite only members
  })

  test('see nothing of what admins do', async ({ page }) => {
    const asked: string[] = []
    page.on('request', (request) => asked.push(new URL(request.url()).pathname))
    const members = people().map((person) => (person.user_id === 'u1' ? member('u1', 'Nina', 'editor') : person))
    await withMembers(page, 'editor', { members, waiting: [waiting('tom', 'Tom')], open: [invitation('kim', 'open')] })
    await page.goto(PAGE)
    await expect(page.getByRole('heading', { name: '4 members' })).toBeVisible()
    await expect(row(page, 'Nina')).toContainText('(you)')
    await expect(page.getByRole('button', { name: /^Remove/ })).toHaveCount(0)
    await expect(page.getByRole('combobox')).toHaveCount(0)
    for (const hidden of ['Invite people', 'Analytics']) await expect(page.getByRole('link', { name: hidden })).toHaveCount(0)
    for (const text of ['want to join', 'open invitation', 'LARK-7K3P-9QXM']) await expect(page.getByText(text)).toHaveCount(0)
    // The server would refuse these, so the page does not even ask.
    expect(asked.filter((path) => /joining|invitations|\/organizations\/o1\/join-requests|analytics/.test(path))).toEqual([])
    await page.goto(`${PAGE}/invite`)
    await expect(page.getByLabel('Email addresses')).toHaveCount(0)
  })
})

test('everything appears together, and nothing jumps', async ({ page }) => {
  const many = Array.from({ length: 30 }, (_, i) => member(`m${i}`, `Person ${i}`, 'member'))
  await withMembers(page, 'owner', { members: many, waiting: [waiting('eva', 'Eva')], open: [invitation('ida', 'open')] })
  let send = () => {}
  const isSent = new Promise<void>((resolve) => (send = resolve))
  await page.route(`**/api/v1${API}/joining`, async (route) => {
    await isSent
    return route.fallback()
  })
  await page.addInitScript(() => {
    const shifts: number[] = ((window as unknown as { shifts: number[] }).shifts = [])
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) shifts.push((entry as unknown as { value: number }).value)
    }).observe({ type: 'layout-shift', buffered: true })
  })
  await page.goto(PAGE)
  await expect(page.getByRole('main').getByText('Loading…')).toBeVisible()
  await expect(page.getByRole('list', { name: 'Members' })).toHaveCount(0)
  send()
  await expect(page.getByRole('list', { name: 'Members' }).getByRole('listitem')).toHaveCount(30)
  await expect(page.getByRole('heading', { name: '1 person wants to join' })).toBeVisible()
  await expect(page.getByText('LARK-7K3P-9QXM').first()).toBeAttached()
  await page.waitForTimeout(200)
  const shifts = await page.evaluate(() => (window as unknown as { shifts: number[] }).shifts)
  expect(shifts.reduce((sum, value) => sum + value, 0)).toBeLessThan(0.1)
})

test('a part that fails does not hide the others', async ({ page }) => {
  await withMembers(page)
  let asked = 0
  await answer(page, `GET ${API}/invitations`, 500, () => {
    asked += 1
    return problem('error', 'The invitations could not be loaded.')
  })
  await page.goto(PAGE)
  await expect(page.getByText('The invitations could not be loaded.')).toBeVisible()
  await expect(row(page, 'Ben')).toBeVisible()
  await page.waitForTimeout(500)
  expect(asked).toBeLessThanOrEqual(2) // and not again and again
})
