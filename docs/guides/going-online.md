# Going online

How Evidoc runs on one server, for everybody on the internet. Reasons: [ADR 0019](../decisions/0019-one-server.md).

> State on 2026-12-27: tried on a developer's computer as a rehearsal. It has **not run on a real server yet.**

## What you need

- A Linux server with Docker, at least 4 GB of memory, and the ports 80 and 443 open. Intel and ARM processors both work.
- A name that leads to the server, such as `evidoc.example.org`. Without it, there is no certificate for HTTPS.

## Rehearsal on your own computer

It is separate from the development app: other containers and other data. It needs the ports 80 and 443, but no name and no certificate.

```bash
./infrastructure/production/new-env.sh evidoc.test .env.rehearsal
printf 'CADDY_OPTIONS=local_certs\nPUBLIC_BIND=127.0.0.1\n' >> .env.rehearsal
export COMPOSE_FILE=docker-compose.production.yml COMPOSE_ENV_FILES=.env.rehearsal

docker compose up -d --build --wait
python3 infrastructure/production/check.py evidoc.test --rehearsal

# Deletes the rehearsal and its data. Keep "-p evidoc": it makes sure that the development app is never meant.
docker compose -p evidoc -f docker-compose.production.yml --env-file .env.rehearsal down -v
```

Never type this last command on the real server: there, `evidoc` is the real app.

On Windows, run this in Git Bash, with `python` instead of `python3`.

## On the server

```bash
./infrastructure/production/new-env.sh evidoc.example.org     # writes .env with random passwords
export COMPOSE_FILE=docker-compose.production.yml
docker compose up -d --build --wait
python3 infrastructure/production/check.py evidoc.example.org
```

`new-env.sh` never replaces an existing file, because the app could not open its data with new passwords. Keep a copy of `.env` in a password manager.

The app starts in test mode and without emails. The settings for both are in `.env`. After a change, run `docker compose up -d` again.
If a setting would be dangerous, the API does not start, and `docker compose logs api` names it.

## Backups

```bash
./infrastructure/production/backup.sh                                  # saves into backups/<time>
./infrastructure/production/restore.sh backups/2026-12-27_03-00-00     # asks first, then replaces everything
```

- The app keeps running during a backup, and is off for about half a minute during a restore.
- The newest 7 are kept. A damaged backup is refused before anything changes.
- A backup contains private documents and is **not encrypted**. It does not contain `.env`.
- A backup on the same server does not help if the server is lost. Copying it somewhere else is still open.

To take the data of the development app along, make the backup with `COMPOSE_FILE=docker-compose.yml`. This was not tried yet. Accounts with a known password, such as those of the demo data, must be
locked **before** the website is open to others.
