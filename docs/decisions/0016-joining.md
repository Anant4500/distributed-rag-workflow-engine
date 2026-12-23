# ADR 0016 — How people join an organization

- Status: implemented and tested
- Date: 2026-12-23
- How it works for people, with diagrams: [Login system](../login-system.md)

## Problem

An owner or admin could add anybody who had registered, without asking them. Nobody could ask to join, there were no names, and a password could not be changed.

## Decision

- **Two ways in:** a personal invitation link *and* the organization ID, or the ID alone and the approval of an owner or admin. Adding people directly is gone.
- **Signing in needs only email and password.** The ID is entered once.
- **The ID is not a password.** Many people know it. It can be shown to owners and admins at any time, so it is stored as it is, and it can be replaced.
- **A link is a secret.** It has 256 random bits, works once and for 7 days, and only its hash is stored. The secret is behind the `#` of the address, which browsers never send to a server, and it is always in the
  body of a request. So it is in no log.

### How it is built

| Part | Where |
|---|---|
| Logic | `backend/app/services/joining.py`, `join_codes.py`; `admit` in `organizations.py` is the only way to become a member |
| Tables | `invitations` (only open ones: a used or canceled one is deleted), `join_requests`; `organizations.join_code`, `users.name` |
| Tests | `backend/tests/test_joining.py` |

In the code, the organization ID is called **join code**, because `organization_id` is already the internal number of an organization.

**Row-level security.** Somebody who joins is not a member yet, so the database hides the organization from them. Three small functions may look past that. Each answers one question: which invitation belongs to this hash, which organization has this ID, and
where has the current user asked to join. Only after a link or an ID was found is the tenant context set, for that one organization. People can read their own request and take it back, but the database refuses that they accept it.

**Many at the same moment.** Every change locks the organization first and its invitations after that. So five wrong IDs are five, also if they arrive together, and two requests cannot wait for each other forever.

**Rights end with the role.** If an admin is removed or becomes a member, the invitations that they made are canceled. Otherwise they could come back with a link that they made for themselves. For the same reason, an admin cannot renew, cancel or replace
an invitation for another admin.

**Changing the password** needs the old one, which is limited like signing in, and ends all other sessions.

## Consequences

- The app cannot send emails. The owner sends the links, and owners and admins see a number on the Members tab when somebody is waiting.
- **Nobody checks who an email address belongs to.** Somebody can register with the address of a colleague and ask to join. The page says so. With an invitation this does not help them, because they do not have the link.
- If somebody has registered with the address of an invited person before, the invited person cannot use the link, because they do not know that password. This needs "forgot password" by email.
- After a password change, other devices can work for up to 15 minutes, until their access token ends ([ADR 0004](0004-authentication-tokens.md)).
- Whoever has the link *and* the ID gets in. If both are sent in one message, the ID protects nothing. The page reminds the owner, but cannot check it.
- The owner sees each link only once. A lost one is replaced by a new one.

## Alternatives

- **The ID at every login:** everybody in the organization knows it, and everybody who has left.
- **Owners create passwords:** they could sign in as their employees, and nobody could prove who did something.
- **The internal ID of the organization as the ID to type:** 36 characters, cannot be replaced, and appears in every address of the app.
- **Keeping used invitations in the table:** more to protect and to clean up. Who invited and accepted whom is in the audit log anyway.
