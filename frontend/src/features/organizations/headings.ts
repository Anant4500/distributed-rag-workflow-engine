/** The headings of the parts of a page. */
export const PART = 'font-display text-[1.19rem] leading-tight font-bold'

export const ROLES = { owner: 'Owner', admin: 'Admin', editor: 'Editor', member: 'Member' }

export const ROLE_TEXTS = {
  owner: 'You are the owner',
  admin: 'You are an admin',
  editor: 'You are an editor',
  member: 'You are a member',
}

/** "1 person", "2 people" */
export const people = (count: number) => (count === 1 ? '1 person' : `${count} people`)
