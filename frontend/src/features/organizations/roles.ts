import type { Role } from './queries'

/** Each role may do what the one before may, and a little more. */
const STEPS: Role[] = ['member', 'editor', 'admin', 'owner']

/**
 * Mirrors the server's rules, to hide what it would refuse. The server decides.
 * Always ask for the lowest role that may do something, and never for "not a member".
 */
export const isAtLeast = (role: Role, lowest: Role) => STEPS.indexOf(role) >= STEPS.indexOf(lowest)
