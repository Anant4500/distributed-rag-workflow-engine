# Login system: how people join an organization and sign in

> **Status: planned, not built yet.** Written on 2026-12-23. This page describes what we want to build. What the app does today is in
> [Today](#today).

## In short

1. **The owner creates an organization** and gets a unique **organization ID**, such as `ACME-7K3P-9QXM`.
2. **People join in one of two ways:**
   - with a personal **invitation link** *and* the organization ID, without waiting, or
   - with the organization ID only, and then an owner or admin has to **accept** them.
3. **The organization ID is entered only once,** when joining.
4. **After that, signing in needs only email and password.**
5. **Everybody chooses their own password.** Nobody else ever knows it, not even the owner.

```mermaid
flowchart TD
    A[Somebody wants to join] --> B{Has an invitation link?}
    B -- Yes --> C[Opens the link, email is already filled in]
    C --> D[Enters name, own password and organization ID]
    D --> E{Is the ID right?}
    E -- Yes --> M[Is a member]
    E -- "No, 5 times" --> L[The link is locked, the owner makes a new one]
    B -- No --> F[Registers with name, email and password]
    F --> G[Enters the organization ID]
    G --> H[Waits for approval and sees nothing yet]
    H --> I{Owner or admin decides}
    I -- Accept --> M
    I -- Reject --> R[Stays outside]
    M --> S[Signs in with email and password from now on]
```

## Words

| Word | Meaning |
|---|---|
| **Organization ID** | A short code that belongs to one organization. Many people know it, so it is **not** a password. It can be replaced |
| **Invitation link** | A personal link for one email address. Works once, for 7 days |
| **Join request** | Somebody without an invitation asks to join, and waits for a decision |
| **Owner, admin, member** | The roles in an organization. They exist already |

## 1. Creating an organization

1. The owner registers with name, email and password.
2. The owner creates an organization and enters its name.
3. The app creates the organization ID and shows it on the Members page.

The ID begins with letters of the name, followed by 8 random characters. Characters that look alike, such as `0` and `O`, are not used, because people read the ID aloud or type it from a message.

## 2. Joining with an invitation

For people whom the owner knows. This is the normal way for employees.

```mermaid
sequenceDiagram
    actor O as Owner
    participant App
    actor E as Employee
    O->>App: Enters the email addresses, also many at once
    App-->>O: One personal link for each address
    O->>E: Sends the link, for example by email
    O->>E: Sends the organization ID in another way, for example by phone
    E->>App: Opens the link
    App-->>E: Page with the email filled in
    E->>App: Name, own password, organization ID
    App->>App: Checks the link and the ID
    App-->>E: Is a member and signed in
```

- **The email is fixed.** It is the one that the owner entered. So nobody can use the link for another address.
- **No approval is needed,** because the owner has chosen this person already.
- **Link and ID must be sent separately.** Together they are the proof: something personal (the link) and something from the company (the ID). If both are in the same message, whoever gets that message has both, and the ID protects nothing. So the app never shows the
  ID next to a link, and reminds the owner.

**If the person has an account already,** for example from another organization, they sign in with their existing password, enter the new ID once, and are in both organizations.

## 3. Joining without an invitation

For people whom the owner did not think of.

1. The person registers with name, email and password.
2. They enter the organization ID.
3. They see "Waiting for approval". Until then they see no documents, chats or members.
4. An owner or admin sees the name and email on the Members page, and accepts or rejects, also many people at once.

People who join like this always start as ordinary **members**.

The owner can **switch this way off**. Then only invitations work.

## 4. Signing in every time after that

1. Email and password.
2. Somebody in one organization goes straight to it. Somebody in several chooses one.

The organization ID is not needed any more. The protection comes from something else: **with each request, the app looks up whether the person is still a member.** So somebody who is removed loses access at once, even if they know the ID and
are signed in. This works like that today already.

## Who may do what

| | Owner | Admin | Member |
|---|---|---|---|
| See the organization ID | Yes | Yes | No |
| Replace the ID, switch joining by ID on or off | Yes | No | No |
| Invite members, accept or reject requests | Yes | Yes | No |
| Invite admins | Yes | No | No |

## What can go wrong, and what protects us

| What happens | What protects us |
|---|---|
| The organization ID leaks, for example through a friend | It only allows to *ask*. An owner or admin still decides. The owner can replace the ID |
| An invitation link reaches the wrong person | The organization ID is missing. The link belongs to one email address, works once and only for 7 days. The owner can cancel it |
| Somebody tries many IDs | 5 wrong ones lock an invitation link. Without an invitation, tries are limited per person and internet address |
| Somebody steals a copy of the database | It contains only a hash of each link, never the link. The same is true for passwords |
| A former employee remembers the ID | They could only send a request, which is rejected |
| Somebody sends hundreds of requests | One open request per person and organization, and limits as in [ADR 0015](decisions/0015-limits-and-safe-settings.md) |
| "I never let this person in!" | The audit log keeps who invited, accepted, rejected or removed whom, and who replaced the ID |

If the ID is replaced, members notice nothing. Invitations that are still open need the new ID.

## What we decided against

| Idea | Why not |
|---|---|
| **The organization ID at every login** | Everybody in the organization knows it, and everybody who has left. So it would protect hardly anything, and would be one more thing to type and forget. Once, together with a personal link, it does help |
| **The owner creates usernames and passwords** | The owner could sign in as the employee, and nobody could prove who did something. Chats and workflow results are private today, even from the owner. And a password in an email stays there for years |
| **A username next to the email** | One more thing that has to be unique and can be forgotten. A name is shown to the others, but not used to sign in |
| **Only requests, no invitations** | With 500 employees, somebody would have to check 500 requests |

## Today

- Anybody can register with email and password. There is no name yet.
- An owner or admin adds a person by email, but only somebody who has registered already. That person is not asked.
- Nobody can ask to join, and there is no organization ID that people could use.
- Passwords have at least 12 characters and are stored as Argon2 hashes. Wrong passwords are limited: 5 in 15 minutes. More in [ADR 0004](decisions/0004-authentication-tokens.md).

## What has to change

**Database**

| Table | Change |
|---|---|
| `users` | New: name |
| `organizations` | New: organization ID, and whether joining by ID is allowed |
| `invitations` | New table: email, role, hash of the link, who invited, valid until, wrong tries, used or canceled |
| `join_requests` | New table: person, state (waiting, accepted, rejected), who decided and when |

The new tables get the same protection as all others: an organization can see only its own rows ([ADR 0005](decisions/0005-tenant-context-and-rls.md)).

**Existing data stays.** Each existing organization gets an ID automatically, all members stay members, and people without a name are shown with their email until they enter one.

**Pages**

| Page | Change |
|---|---|
| Register | Name |
| Invitation (new) | Opens from the link |
| Organizations | "Join with an ID", and "Waiting for approval" |
| Members | Organization ID, invitations, and requests to accept or reject. Replaces "Add a registered user" |

## Not included yet

- **The app cannot send emails.** The owner copies the links and sends them. Each link is shown only once, because the app keeps just its hash. A lost link is replaced by a new one.
- **"Forgot password" and confirming an email address** need an email service as well. Without it, anybody can register with the address of somebody else. So before accepting a request, ask the person in another way whether it is really them.
- **A second factor,** such as a code from the phone, is possible later.

All three fit better when the app goes online.
