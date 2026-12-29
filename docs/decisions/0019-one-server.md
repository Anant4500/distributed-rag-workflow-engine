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

Only the **front door** can be reached from outside ([infrastructure/door](../../infrastructure/door/docker-compose.yml)). It is a Caddy: a web server, new in the project, that gets and renews the HTTPS certificates by itself. It belongs to the server and not to Evidoc, because only
one program can have the ports 80 and 443, and other projects should fit on the server as well.

Behind it, Evidoc has a second Caddy with its own rules. It shows the finished website and passes on:

| Address | Goes to |
|---|---|
| `/api/*`, `/health`, `/ready` | the API |
| `/files/organizations/*`, only reading, only with a signature | the file storage |
| everything else | the website |

Website, API and downloads have the same address. So no other website may use the API (`CORS_ORIGINS=[]`), the cookie works without exceptions, and one certificate is enough. Documents are sent with a rule that nothing in them may run.

### Each part gets only what it needs

| Part | Internet | Database, Redis | Files | Secrets |
|---|---|---|---|---|
| Website (Caddy) | No port open | No | Yes | none |
| API | Yes | Yes | Yes | database, Redis, storage, sign-in, AI |
| Worker for documents | **No** | Yes | Yes | database, Redis, storage |
| Worker for workflows | Yes | Yes | No | database, Redis, AI |
| Worker for emails | Yes | Yes | No | database, Redis, mail service |

The worker that opens uploaded files has the highest risk. If a document broke into it, it could not send anything away. All of our own programs run without administrator rights, and cannot change their own files.

### Sharing the server

Each part has a maximum for memory, together 4 GB, and for the processor. The two parts with the most work, the API and the worker for documents, get 0.75 cores each. If both want more, visitors come first. [Measured](../benchmarks/server.md): about 1 to 2 GB, and another project stays fast meanwhile.

All projects share the network of the door, but only with their websites. A project there could call Evidoc's website like any visitor, and is counted by its own address. It cannot reach the database, Redis, the files or the API directly.

### Backups

`pg_dump` for the database and one tar archive for the files, read through the S3 API. So a backup does not depend on MinIO, and fits AWS S3 as well.

## Consequences

- If the server is down, everything is down. That is acceptable for a demo.
- We are responsible for updates and backups, which a managed database would do.
- The visitor's address comes from the front door, which always has the same address in its network. Evidoc believes only that one. `check.py` tries to invent another.
- There is no list of all requests in Caddy, because links to documents contain their signature. The API logs requests without it.

## Alternatives

- **AWS with managed services, as in the booklet:** better known and less work, but not free for long. The app can still move there, because only settings change.
- **Vercel or Netlify:** good for the website, but the workers must run all the time. The rest would need a server anyway.
- **One Caddy for everything, inside Evidoc:** simpler, and it was built first. But a second project would have no way in, or its settings would be in Evidoc's files.
- **nginx:** as good as Caddy, but needs a second program for the certificates.
- **Kubernetes:** made for many servers. We have one.
