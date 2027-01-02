# Going online

How Evidoc runs on one server, for everybody on the internet. Reasons: [ADR 0019](../decisions/0019-one-server.md).

> State on 2026-12-30: tried on a developer's computer as a rehearsal. It has **not run on a real server yet.**

Visitors come through a **front door**, which has the certificates and sends each address to its project. So several projects can share the server.

## What you need

- A Linux server with Docker, the ports 80 and 443 open, and 4 GB of memory for Evidoc ([measured](../benchmarks/server.md): 1 to 2 GB). Intel and ARM processors both work.
- A name that leads to the server, such as `evidoc.example.org`. Without it, there is no certificate for HTTPS.

## Rehearsal on your own computer

It is separate from the development app: other containers and other data. It needs the ports 80 and 443, but no name and no certificate.

```bash
DOOR_BIND=127.0.0.1 DOOR_OPTIONS=local_certs docker compose -f infrastructure/door/docker-compose.yml up -d --wait
./infrastructure/production/new-env.sh evidoc.test .env.rehearsal

export COMPOSE_FILE=docker-compose.production.yml COMPOSE_ENV_FILES=.env.rehearsal
docker compose up -d --build --wait
./infrastructure/door/add-site.sh evidoc.test evidoc-web:80
python3 infrastructure/production/check.py evidoc.test --rehearsal

# Deletes the rehearsal and its data. Keep "-p evidoc": it makes sure that the development app is never meant.
docker compose -p evidoc -f docker-compose.production.yml --env-file .env.rehearsal down -v
docker compose -p door -f infrastructure/door/docker-compose.yml down -v
rm .env.rehearsal infrastructure/door/config/sites/evidoc.test.caddy
```

Never type these last commands on the real server: there, `evidoc` is the real app.

On Windows, run this in Git Bash, with `python` instead of `python3`.

## On the server

```bash
docker compose -f infrastructure/door/docker-compose.yml up -d --wait     # once for the whole server

./infrastructure/production/new-env.sh evidoc.example.org     # writes .env with random passwords
export COMPOSE_FILE=docker-compose.production.yml
docker compose up -d --build --wait
./infrastructure/door/add-site.sh evidoc.example.org evidoc-web:80
python3 infrastructure/production/check.py evidoc.example.org
```

`new-env.sh` never replaces an existing file, because the app could not open its data with new passwords. Keep a copy of `.env` in a password manager.

The app starts in test mode and without emails. The settings for both are in `.env`. After a change, run `docker compose up -d` again.
If a setting would be dangerous, the API does not start, and `docker compose logs api` names it.

**To check on the first real server:** visitors must be counted by their own address. Enter wrong passwords from a phone without Wi-Fi until it is blocked, and sign in from another connection. On Docker Desktop, this cannot be tested, because all visitors look the same there.

## More projects on the same server

1. The project must open no port 80 or 443 itself.
2. Its website joins the network of the door, with a name that no other project has. Databases never join it.

   ```yaml
   services:
     web:
       networks:
         default:
         door: { aliases: [other-web] }
   networks:
     door: { external: true }
   ```

3. `./infrastructure/door/add-site.sh other.example.org other-web:80`. The other projects go on without a pause. If something is wrong with the entry, nothing changes.

Give each project maximums for memory and processor (`mem_limit`, `cpus`). Those of Evidoc are in `docker-compose.production.yml`, together 4 GB.

## Backups

```bash
./infrastructure/production/backup.sh                                  # saves into backups/<time>
./infrastructure/production/restore.sh backups/2026-12-27_03-00-00     # asks first, then replaces everything
```

- The app keeps running during a backup, and is off for about half a minute during a restore.
- The newest 7 are kept. A damaged backup is refused before anything changes.
- Each contains all files. So the limit for all files together, `MAX_STORAGE_MB_TOTAL`, is only 3 GB for a disk of 100 GB ([why](../decisions/0015-limits-and-safe-settings.md)). With a smaller disk, choose a smaller number in `.env`.
- A backup contains private documents and is **not encrypted**. It does not contain `.env`.
- A backup on the same server does not help if the server is lost. Copying it somewhere else is still open.

To take the data of the development app along, make the backup with `COMPOSE_FILE=docker-compose.yml`. This was not tried yet. Accounts with a known password, such as those of the demo data, must be
locked **before** the website is open to others.
