# ADR 0019 — Online on one server

- Status: implemented, tried as a rehearsal on a developer's computer, not online yet
- Date: 2026-12-27

## Problem

The app has nine parts that must run all the time. The booklet names AWS with managed services. That costs about $30 to 35 a month after the free time, and the demo should still work in 2028.

## Decision

**Everything runs on one server, with Docker Compose.** The first choice is a free ARM server of Oracle. The same files work on any Linux server, so a move means: copy the backup, start, change the address.

[docker-compose.production.yml](../../docker-compose.production.yml) is a file of its own and not a change on top of the development file. There, code is mounted live and all ports are open for the developer. Forgetting to switch off one of
these things would be a security hole. GitHub checks that no setting is missing in it.

### One door

Only **Caddy** can be reached from outside. It is new in the project: a web server that gets and renews the HTTPS certificate by itself. It shows the finished website and passes on three things:

| Address | Goes to |
|---|---|
| `/api/*`, `/health`, `/ready` | the API |
| `/files/organizations/*`, only reading, only with a signature | the file storage |
| everything else | the website |

Website, API and downloads have the same address. So no other website may use the API (`CORS_ORIGINS=[]`), the cookie works without exceptions, and one certificate is enough. Documents are sent with a rule that nothing in them may run.

### Each part gets only what it needs

| Part | Internet | Database, Redis | Files | Secrets |
|---|---|---|---|---|
| Caddy | Yes | No | Yes | none |
| API | Yes | Yes | Yes | database, Redis, storage, sign-in, AI |
| Worker for documents | **No** | Yes | Yes | database, Redis, storage |
| Worker for workflows | Yes | Yes | No | database, Redis, AI |
| Worker for emails | Yes | Yes | No | database, Redis, mail service |

The worker that opens uploaded files has the highest risk. If a document broke into it, it could not send anything away. All of our own programs run without administrator rights, and cannot change their own files.

### Backups

`pg_dump` for the database and one tar archive for the files, read through the S3 API. So a backup does not depend on MinIO, and fits AWS S3 as well.

## Consequences

- If the server is down, everything is down. That is acceptable for a demo.
- We are responsible for updates and backups, which a managed database would do.
- The visitor's address comes from Caddy, and the API believes only its network (`FORWARDED_ALLOW_IPS`). `check.py` tries to invent one.
- There is no list of all requests in Caddy, because links to documents contain their signature. The API logs requests without it.

## Alternatives

- **AWS with managed services, as in the booklet:** better known and less work, but not free for long. The app can still move there, because only settings change.
- **Vercel or Netlify:** good for the website, but the workers must run all the time. The rest would need a server anyway.
- **nginx:** as good as Caddy, but needs a second program for the certificates.
- **Kubernetes:** made for many servers. We have one.
