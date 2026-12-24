# Login system: how people join an organization and sign in

> **Status: built and tested on 2026-12-23, emails on 2026-12-24.** This page says how it works. How it is built is in [ADR 0016](decisions/0016-joining.md)
> and, for emails, in [ADR 0017](decisions/0017-emails.md).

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
| **Owner, admin, editor, member** | The roles in an organization |

## 1. Creating an organization

1. The owner registers with name, email and password.
2. The owner creates an organization and enters its name.
3. The app creates the organization ID and shows it on the Members page, to owners and admins only.

The ID begins with letters of the name, followed by 8 random characters. Characters that look alike, such as `0` and `O`, are not used, because people read the ID aloud or type it from a message.
Small letters, spaces and missing dashes do not matter.

## 2. Joining with an invitation

For people whom the owner knows. This is the normal way for employees.

```mermaid
sequenceDiagram
    actor O as Owner
    participant App
    actor E as Employee
    O->>App: Enters the email addresses, also many at once
    App-->>O: One personal link for each address
    App->>E: Sends the link by email (or the owner copies and sends it)
    O->>E: Sends the organization ID in another way, for example by phone
    E->>App: Opens the link
    App-->>E: Page with the email filled in
    E->>App: Name, own password, organization ID
    App->>App: Checks the link and the ID
    App-->>E: Is a member and signed in
```

- **The email is fixed.** It is the one that the owner entered. So nobody can use the link for another address.
- **No approval is needed,** because the owner has chosen this person already.
- **By email or by hand.** The app sends the links, up to 50 per day and organization. For everybody else, and if the owner prefers it, the page shows links to copy.
- **Link and ID must be sent separately.** The ID is never in the email. Together they are the proof: something personal (the link) and something from the company (the ID). If both are in the same message, whoever gets that message has both, and the ID protects nothing. So the text that the owner
  copies contains only the links, and the page reminds them.

If one of many addresses has a typing mistake, the page names it, and all others are invited.

**If the person has an account already,** for example from another organization, they sign in with their existing password, enter the new ID once, and are in both organizations.

## 3. Joining without an invitation

For people whom the owner did not think of.

1. The person registers with name, email and password.
2. They confirm their address with a link that they get by email.
3. They enter the organization ID.
4. They see "Waiting for approval". Until then they see no documents, chats or members.
5. Owners and admins see a number next to Members in the menu. There they see the name and email, and accept or reject, also many people at once.
6. The person gets the decision by email.

People who join like this always start as ordinary **members**. They can take their request back while it is waiting. After a rejection, they can ask again one day later.

The owner can **switch this way off**. Then only invitations work.

## 4. Signing in every time after that

1. Email and password.
2. Somebody in one organization goes straight to it. Somebody in several chooses one.

The organization ID is not needed any more. The protection comes from something else: **with each request, the app looks up whether the person is still a member.** So somebody who is removed loses access at once, even if they know the ID and
are signed in.

**Changing the password** is on the account page, behind the round button at the bottom left of the menu. It needs the old password, and signs out all other browsers and devices.

**Forgot password:** below the field for the password. The person enters their address, gets a link that works once and for 30 minutes, and chooses a new password. All browsers and devices are signed out. The page never says whether there is
an account with this address. After each change of a password, the person gets an email about it.

## Who may do what

| | Owner | Admin | Editor | Member |
|---|---|---|---|---|
| See the organization ID | Yes | Yes | No | No |
| Replace the ID, switch joining by ID on or off | Yes | No | No | No |
| Invite members, accept or reject requests | Yes | Yes | No | No |
| Invite editors and admins, change roles | Yes | No | No | No |
| Renew or cancel an invitation for a member | Yes | Yes | No | No |
| Renew or cancel an invitation for an editor or admin | Yes | No | No | No |
| Remove members and editors | Yes | Yes | No | No |
| Choose the color of the organization | Yes | No | No | No |
| Add and delete documents | Yes | Yes | Yes | No |
| Ask questions, read documents, start workflows | Yes | Yes | Yes | Yes |

Why there is a role for documents: [ADR 0018](decisions/0018-editor-role.md).

## What can go wrong, and what protects us

| What happens | What protects us |
|---|---|
| The organization ID leaks, for example through a friend | It only allows to *ask*. An owner or admin still decides. The owner can replace the ID |
| An invitation link reaches the wrong person | The organization ID is missing. The link belongs to one email address, works once and only for 7 days. The owner can cancel it |
| Somebody tries many IDs | 5 wrong ones lock an invitation link. Without an invitation, tries are limited per person and internet address |
| Somebody steals a copy of the database | It contains only a hash of each link, never the link. The same is true for passwords |
| A former employee remembers the ID | They could only send a request, which is rejected |
| A removed admin has made a link for themselves before | Their open invitations are canceled when they are removed or lose the role |
| An admin wants the link of another admin | Only owners can renew, cancel or replace an invitation for an admin |
| A member uploads a wrong document, and it appears in everybody's answers | Only editors, admins and owners add documents. Only an owner decides who is an editor |
| Somebody uses a link while signed in as somebody else | The link works only with the invited address. Trying does not use up any of the 5 tries |
| Somebody registers with the address of a colleague | They cannot confirm it, and until then they cannot ask to join. The colleague can take over the account with "forgot password" |
| Somebody gets the link of a colleague's email | A link for a password works once, for 30 minutes. The colleague gets an email about the change |
| Somebody sends hundreds of requests | One open request per person and organization, one day of pause after a rejection, and limits as in [ADR 0015](decisions/0015-limits-and-safe-settings.md) |
| "I never let this person in!" | The audit log keeps who invited, accepted, rejected or removed whom, and who replaced the ID |

If the ID is replaced, members notice nothing. Invitations that are still open need the new ID.

## What we decided against

| Idea | Why not |
|---|---|
| **The organization ID at every login** | Everybody in the organization knows it, and everybody who has left. So it would protect hardly anything, and would be one more thing to type and forget. Once, together with a personal link, it does help |
| **The owner creates usernames and passwords** | The owner could sign in as the employee, and nobody could prove who did something. Chats and workflow results are private today, even from the owner. And a password in an email stays there for years |
| **A username next to the email** | One more thing that has to be unique and can be forgotten. A name is shown to the others, but not used to sign in |
| **Only requests, no invitations** | With 500 employees, somebody would have to check 500 requests |

## Not included yet

- **A real mail service.** On a developer's computer, all emails go to a test mailbox at http://127.0.0.1:8025. Going online needs an account at a mail service and an own domain.
- **Changing the email address** of an account. With a typing mistake in it, people have to register again.
- **People from before** have no name yet. They are shown with their email until they enter one on the account page.
- **A second factor,** such as a code from the phone, is possible later.

