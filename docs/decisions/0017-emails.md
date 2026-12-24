# ADR 0017 — Emails, "forgot password" and confirmed addresses

- Status: implemented and tested with a test mailbox. No email was sent to a real person yet
- Date: 2026-12-24
- How it works for people: [Login system](../login-system.md)

## Problem

The app could not send emails. Whoever forgot their password was locked out for good, anybody could register with the address of somebody else, and owners had to
send every invitation link themselves.

## Decision

- **Six emails:** a link for a new password, a link to confirm an address, invitations, and three notices (password changed, request accepted, request rejected).
- **SMTP, the language of all mail servers.** By default, everything goes to the test mailbox [Mailpit](https://github.com/axllent/mailpit) in Docker, which passes nothing on. A real service such as Resend
  needs only other settings (`.env.example`). Python can speak SMTP itself, so there is no new package.
- **`EMAIL_DELIVERY=off` is possible.** Then owners copy links as before, there is no "forgot password", and nobody has to confirm an address.

### How an email is sent

```
request -> row in "emails", in the same transaction -> message -> email-worker
worker  -> claim -> make a new link -> mail server -> "sent"
sweep   -> every 30 s: which ones are past their due_at? send the message again
```

This is the way of [ADR 0007](0007-async-ingestion.md): PostgreSQL knows what has to be done, and Redis only carries the message. A lost message, a dead worker and one that wakes up too late are
covered in the same way. A mail server that is not reachable is tried 5 times, with pauses of about 30 seconds, 2, 8 and 32 minutes. An address that does not exist is not tried again.

**The link is made just before sending, and only its hash is stored.** So no table, message or log ever contains a link that works. Each try has a new link, which replaces the one before.

**A worker of its own.** `email-worker` is the only container that is given the password of the mail service. The worker that opens uploaded files does not have it, and somebody who waits for a link does not wait
for a document or a workflow.

### Security

| Danger | What the app does |
|---|---|
| Finding out who has an account | "Forgot password" always gives the same answer. It is sent *before* the app looks for the account, so its duration tells nothing either |
| A stolen or old link | Works once. 30 minutes for a password, 24 hours for an address, 7 days for an invitation. A newer one replaces it |
| Somebody knows the old password | A new one ends all sessions, and an email tells the person |
| Registering with a foreign address, and waiting until its owner clicks | Confirming needs the link **and** being signed in to that account. Opening the page alone does nothing |
| Links to a foreign website | The address in emails is a setting and never taken from the request. Whoever sends a request could name their own website, and would then get the links of others |
| Unwanted emails to strangers | Only people with a confirmed address can send invitations. 50 emails per day and organization. Canceling an invitation gives nothing back |
| Names of organizations as a message | Shown only as text, at most 60 characters, and not at all if they look like an address |
| Filling a mailbox | 3 links per hour for each address, 10 per hour and 20 per day for each internet address. Counted for unknown addresses as well |
| Using up the emails of everybody | 90 per day for the whole app, because free plans allow about 100. 20 of them are kept for accounts, so invitations cannot use them up |
| Reading emails on the way | In production, the API refuses to start without encryption, and the certificate of the mail server is checked |

**After five wrong passwords, a new one works at once.** People who forgot theirs have often used up their tries. A valid link lifts the block, for this account and internet address.

**The organization ID is never in an email.** With an invitation link, it would be useless: whoever reads the email would have both.

**A confirmed address.** Until then, people can sign in, but not ask to join, create an organization or send invitations. Using a link that only the mailbox got also counts: for a new password, or an invitation that the app has sent. An
invitation link that an owner has copied proves nothing. Accounts from before count as confirmed, because nobody could do it earlier.

### Tables

| Table | Contents | Row-level security |
|---|---|---|
| `emails` | who gets what kind of email, its state and tries. **No text and no link** | The organization, or for accounts only the person |
| `account_links` | the hash of a link, its purpose and end | No, like `refresh_tokens`: it is found by its secret before it is known who somebody is |

New columns: `users.email_confirmed_at`, `invitations.sent_by_email`. Sent emails are forgotten after 30 days.

## Consequences

- One or two more containers: `email-worker` needs about 125 MB, and `mailpit` 10 MB, only for development.
- "Sent" means that the mail server has accepted the email. The app does not learn whether it arrived.
- In rare cases, an email arrives twice, for example if a worker dies after sending and before saving that. Then the second link is the one that works.
- An account whose address does not exist, such as those of the demo data, cannot use "forgot password" with a real mail service.
- One person with much patience can still use up the daily number of a free plan. Emails then wait until the next day, except for links that would be too old. A larger plan solves this.
- The block after wrong passwords is lifted only where the link was used. On another device, it can last up to 15 minutes.
- Registering still tells whether an address has an account.

## Alternatives

- **The interface of one mail service:** a little more information, such as emails that came back. But the code would belong to one company, and the test mailbox would not understand it.
- **Sending in the request:** simple, but people would wait for the mail server, and an email would be lost if it is not reachable. For "forgot password", the time would tell who has an account.
- **Signing in with a link instead of a password:** nothing to forget, but whoever reads the mailbox for a moment is in, and nobody can sign in while emails do not work.
- **Signing in directly after choosing a new password:** one step less. With our way, people notice at once whether they typed what they meant, and password managers save the right one.
