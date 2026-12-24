# ADR 0006 — Document upload and private storage

- Status: accepted
- Date: 2026-12-19

## Decision

- **Files go through the API**, which validates them before storing. Limit: 20 MB.
- **Nothing the client says is trusted.** The extension must be `.pdf` or `.txt`, the declared type
  must not contradict it, and the content must agree: a PDF starts with `%PDF-`, text is valid UTF-8.
- **Size is enforced twice.** `BodyLimitMiddleware` stops oversized requests while they arrive
  (a client can omit `Content-Length`); validation then checks the exact file size.
- **Storage keys use our own IDs only:** `organizations/<org>/documents/<document>`. The original
  filename is display data in PostgreSQL and can never influence a path.
- **The bucket is private.** Downloads use a signed URL, created after the access check, valid for
  60 seconds, and always served as an attachment so the browser never runs the content.
- **Duplicates** (same SHA-256) are refused within an organization. Not across organizations, since
  that would reveal that another tenant has the file.
- **Adding and deleting:** editors, admins and owners, since 2026-12-24 ([ADR 0018](0018-editor-role.md)). Before, every member could add documents and delete their own.

## Two systems, no shared transaction

PostgreSQL and object storage cannot commit together, so the order of steps is chosen to make a
failure harmless:

| | Order | If it fails halfway |
|---|---|---|
| Upload | insert row, store file, commit | At worst an unlisted file remains |
| Delete | delete row, delete file, commit | At worst the document is still listed; delete again |

## Alternatives

- *Browser uploads directly to S3 with a signed URL:* better for very large files, but content can
  only be checked afterwards. Reconsider if the limit grows.
- *Streaming downloads through the API:* revocable at any moment, but ties up an API worker for each
  download.

## Known limits

- A signed URL works for anyone who holds it, until it expires.
- There is no virus scan, and a file that starts with `%PDF-` may still be broken. The Week 4
  worker handles that during text extraction.
- If the process is killed between storing a file and committing, the file is orphaned. A clean-up
  job can compare the bucket with the table; none exists yet.
- The API holds a database connection while a file is being stored. Acceptable at this scale.
