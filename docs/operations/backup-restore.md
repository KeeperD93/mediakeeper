# Backup restore runbook

> **Audience.** This runbook is the operator-facing companion to the
> in-code restore primitives (`backend/services/backup/restore.py` and
> `POST /api/backup/restore*` endpoints). It documents the **manual**
> end-to-end recovery procedure that you have to run yourself in a real
> incident, because the application code does **not** replay
> `pg_dump.sql` automatically.
>
> **Scope.** Restoring an instance from a `mediakeeper_backup_*.zip`
> archive: PostgreSQL relational data + Fernet-encrypted settings +
> KV applicative state.
>
> **Out of scope.** Off-site replication setup, cron schedule design,
> incident triage / escalation flow — those live in
> [`runbook-incidents.md`](runbook-incidents.md) (see §10).

---

## 1. Why this runbook exists

`POST /api/backup/restore` (and its `upload-restore*` variants) only
restores the **applicative key/value layer**: `settings`,
`preferences`, `scheduler`, `watchlist`. It deliberately ignores
`pg_dump.sql` and never writes the embedded Fernet key on disk.

A ZIP restore replaces the settings: one the archive does not hold goes
back to its default. Three kinds of values never change, whatever the
archive holds:

- those tied to the installation: the date of the last media
  announcement, the last subtitle check, the setup wizard state, the
  backup folder, the languages of the libraries and who can open them,
  the keys the phones are notified with, unless the server has none it
  can read, and the state of the full recalculation of trophies and XP;
- how long backups, chat messages and rejected reports are kept, because
  a shorter delay would delete what the current one protects; for the
  [trash](duplicates-trash.md), the longer of the two
  delays holds;
- the pause days of the day streaks and the last sign of life of the
  server, which go with the watch history: a ZIP restore leaves it alone.

The contact given to the notification services is replaced by the one of
the archive, and stays when the archive holds none: without it, nothing
is sent, unless `FRONTEND_ORIGIN` is set and stands in for it.

Fingerprints of people erased at their request are never removed, so a
restore cannot give them an account back.

A single JSON file only writes the settings it holds, apart from these
values. If a restore turns GDPR back on, every pending deletion request
starts a full new delay, as it does from the GDPR screen.

A backup none of whose secrets can be read with the current key is
refused, and nothing changes. If you have its original key, put it back
in place, then restart; the `MEDIAKEEPER_ENCRYPTION_KEY` variable, when
set, takes precedence over the file. Secrets saved with the current key
and absent from the backup, such as notification channels, then become
unreadable and must be entered again. If only some secrets of a backup
are unreadable, they are skipped: those settings are left unchanged and
the rest is restored.

In a real incident (database corruption, full host wipe, fresh
install), that endpoint alone is **not enough**: the relational tables
must be re-created from the SQL dump *first*, and the Fernet key must
be put back in place — otherwise the encrypted secrets stay unreadable.

This runbook fills that gap: a drill on a throwaway database (section 4), then
the real recovery (section 5). Both were played as they are written (section 9).

---

## 2. Anatomy of a backup ZIP

A backup ZIP produced by the current code (`manifest.version = "1.1"`)
contains:

```
mediakeeper_backup_YYYYMMDD_HHMMSS[_<label>].zip
├── manifest.json              metadata + components + encryption_key block
├── settings.json              applicative KV (sensitive values stay Fernet-encrypted)
├── preferences.json           per-user UI preferences
├── scheduler.json             scheduler tasks (replayed as UPDATE only, not CREATE)
├── watchlist.json             scanner snapshots
├── pg_dump.sql                full SQL dump (--clean --if-exists --no-owner --no-acl)
├── secrets/.encryption_key    active Fernet key (44 bytes, base64) — when persistent
└── logs/*.txt                 optional log bundle
```

Inspect a ZIP without extracting it:

```bash
unzip -l mediakeeper_backup_YYYYMMDD_HHMMSS.zip
```

Read the manifest only (no key extraction):

```bash
unzip -p mediakeeper_backup_YYYYMMDD_HHMMSS.zip manifest.json | jq .
```

Look for:

- `version` → must be `"1.1"` for this runbook.
- `components.pg_dump` → must be `true` if you expect database data.
- `failed` → parts that could not be exported; `[]` for a complete
  backup, `["logs"]` when only the log files are missing (the backup
  still counts as complete). Older archives don't have this field: check
  that `unzip -l` lists `pg_dump.sql`.
- `encryption_key.status` → `"included"` or `"absent"`.

### Which backups are kept

The retention policy (*Settings → Backups*) runs after every complete
backup, manual or automatic:

- **By duration** deletes the backups older than the number of days set.
- **By count** keeps the last N *complete* backups that hold
  `pg_dump.sql` and the last N that do not, and deletes what is older
  than them: a series of backups of the settings alone never pushes out
  one that holds the database. An incomplete backup does not count; it
  goes with the older ones of its kind or, without the database, as soon
  as N complete ones of one kind, whichever it is, are newer. A kind you
  no longer make stays as it is: delete those you do not need from the
  list, each one holds the encryption key.
- **Disabled** keeps them all.

**Always keep the last three complete backups**, ticked at first, adds to
the first two: the three most recent ones that hold `pg_dump.sql` and lack
nothing asked for stay, however old they are, even when you only keep one.
Unticked, the first backup made after a stop longer than the duration set
deletes every older one.

Whatever the setting, three kinds of backups are never deleted
automatically: the one just made, the last one that holds `pg_dump.sql`,
even once the database part is no longer ticked, and any archive that
cannot be read. Delete those yourself from the list once you have
checked them. An archive dated after the backup just made is neither
deleted nor counted: its date is wrong, or another backup ended at the
same moment. A symbolic link in the folder is neither listed nor deleted.

An automatic backup that ends incomplete is tried again after 5, 15,
then every 30 minutes. Each new archive replaces the incomplete one of
the try before, unless that one is the last to hold the database. A
manual backup is never taken for such a try, nor is an archive you put
back in the folder, unless it is the very try the next one is about to
replace.

The age of a backup is the date of its file, not the one in its name:
keep that date when you copy archives back into the folder, or they pass
for the most recent ones.

---

## 3. Pre-requisites

Before starting the restore, confirm you have:

- **Operator host** with: `unzip`, an `ssh` / `scp` client, and a
  container runtime (Docker Engine or compatible) **OR** a native
  PostgreSQL 16 client (`psql` ≥ 16). The drill that produced this
  runbook was run from Windows 11 + Docker Desktop on WSL2.
- **An archive your own installation made.** Never replay one that comes
  from somebody else.
- **Read access to the backup source** — typically read-only SSH onto
  the NAS pointing at `BACKUP_PATH`. **Never rely on the NAS being
  writable**; copy the ZIP off it before doing anything.
- **The Fernet key** — embedded in the ZIP under
  `secrets/.encryption_key`, **or** retrievable from the original
  host's `/data/.encryption_key`, **or** held in
  `MEDIAKEEPER_ENCRYPTION_KEY` of the original deployment. Without it,
  encrypted settings will read back as empty strings after restore and
  silently break every external integration.
- **No database password**: the commands below run inside the container,
  which does not ask for one. The target keeps its own, generated in
  `/data/.pg_password` at its first start.
- **A staging area** isolated from production, where the archive can be
  extracted, then erased. In a clone of the repository, use `drill/` at
  its root (already in `.gitignore`).

> ⚠️ **Treat the ZIP as a secret.** It contains the active Fernet
> key. Anyone with the ZIP can decrypt every API key, webhook and
> password stored in `settings`. Do not commit it, do not push it to a
> chat platform, do not paste its contents.

---

## 4. Procedure — drill restore on an isolated container

The procedure below is the exact sequence used during the validation
drill. It restores the ZIP into a **disposable** PostgreSQL container
and verifies that the data + Fernet key are intact, **without
touching the production database**.

### 4.1 Identify and copy the source ZIP

From the operator host, list candidates on the NAS (read-only):

```bash
ssh -p <port> <user>@<nas> "ls -lt <BACKUP_PATH>/*.zip | head -5"
```

Pick the most recent one whose filename matches
`mediakeeper_backup_YYYYMMDD_HHMMSS*.zip`, then copy it locally:

```bash
scp -O -P <port> <user>@<nas>:<BACKUP_PATH>/<filename>.zip ./drill/
```

The `-O` flag forces the legacy SCP transfer. It is required when the
NAS does not expose an SFTP subsystem (default on stock Synology
DSM); without it, `scp` fails with `subsystem request failed on
channel 0`.

Verify the file size matches what you saw on the NAS — that's a
cheap integrity check.

### 4.2 Extract locally (inside the staging area)

```bash
unzip -q ./drill/<filename>.zip -d ./drill/<filename>/
```

Then read the manifest and confirm:

```bash
cat ./drill/<filename>/manifest.json | jq .
```

- `encryption_key.status` should be `"included"`.
- `secrets/.encryption_key` should exist and be exactly **44 bytes**.
- `failed` should not contain `pg_dump`. On an older archive without
  this field, check that `pg_dump.sql` exists and is not empty.
- Otherwise, delete `./drill/<filename>/` and go back to 4.1 with an
  older ZIP.

### 4.3 Spin up an ephemeral PostgreSQL container

```bash
docker run --rm -d --name mk-drill-pg \
  -e POSTGRES_PASSWORD=drill \
  -p 55432:5432 \
  postgres:16
```

- `--rm` ensures the container disappears on stop.
- No `-v` flag → no persistent volume; the database vanishes with
  the container.
- Port `55432` is deliberately non-default to avoid colliding with
  any local instance on `5432`.

If you need to reproduce the production locale exactly (the bundled
container defaults to `en_US.utf8` whereas production uses `C`),
add `-e LANG=C -e LC_ALL=C`. The drill ran without it because the
restore does not touch the cluster locale; the application code
relies on explicit `LOWER()` casts so it is locale-tolerant.

Wait until the cluster is ready:

```bash
for i in $(seq 1 30); do
  docker exec mk-drill-pg pg_isready -h localhost -U postgres -q && break
  sleep 1
done
```

### 4.4 Create the target database

```bash
docker exec mk-drill-pg createdb -U postgres mediakeeper_drill
```

Use a name that is **not** `mediakeeper_db` — that nominal mismatch is
your last line of defence against accidentally replaying a dump on
the production database.

### 4.5 Replay `pg_dump.sql`

```bash
docker cp ./drill/<filename>/pg_dump.sql mk-drill-pg:/tmp/pg_dump.sql
docker exec mk-drill-pg grep "^-- PostgreSQL database dump complete" /tmp/pg_dump.sql
docker exec mk-drill-pg psql -U postgres -d mediakeeper_drill \
  -f /tmp/pg_dump.sql > drill_psql.out 2> drill_psql.err
echo "exit=$?  stderr lines=$(wc -l < drill_psql.err)"
```

Expected outcome:

- the `grep` prints its line: without it, the dump is empty or cut
  short, which `psql` does not say
- exit code `0`
- `drill_psql.err` empty (zero lines)
- `drill_psql.out` ends with a series of `ALTER TABLE` statements
  setting up constraints and indexes

If the stderr is non-empty, **stop the procedure** and read the
errors before going further. The dump uses `--clean --if-exists`
so it tolerates a fresh database, but a corrupted SQL file will
surface here.

### 4.6 Spot-check row counts

```bash
docker exec mk-drill-pg psql -U postgres -d mediakeeper_drill -c "
SELECT 'alembic_version' AS table_name, version_num::text AS info, NULL::bigint AS row_count FROM alembic_version
UNION ALL SELECT 'users',           NULL, count(*)::bigint FROM users
UNION ALL SELECT 'settings',        NULL, count(*)::bigint FROM settings
UNION ALL SELECT 'scheduler_tasks', NULL, count(*)::bigint FROM scheduler_tasks;
"
```

Compare against the values you expect from the source instance.
What this check actually validates:

- `alembic_version` matches the migration head the source was on
  when the dump was taken — that's the cheapest way to detect a
  schema-vs-code skew before you restore on a fresh deployment.
- `users`, `settings`, `scheduler_tasks` are non-zero on a populated
  source — zero values mean the dump replayed an empty schema, which
  is rarely what you want.

### 4.7 Verify the Fernet key

The key from the ZIP must successfully decrypt the encrypted
settings restored into the database. The script below does that
without ever printing or persisting the cleartext value.

```python
# drill/fernet_check.py — disposable, deleted by §4.8.
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken
import psycopg2

KEY_FILE = Path("/d/secrets/.encryption_key")  # mounted read-only
PREFIX = "fernet:v1:"

key = KEY_FILE.read_text(encoding="ascii").strip().encode("ascii")
f = Fernet(key)

conn = psycopg2.connect(
    host="host.docker.internal", port=55432,
    user="postgres", password="drill", dbname="mediakeeper_drill",
)
cur = conn.cursor()
cur.execute(
    "SELECT key, value FROM settings "
    "WHERE (key LIKE '%.api_key' OR key LIKE '%.token' "
    "    OR key LIKE '%.password' OR key LIKE '%.secret' "
    "    OR key LIKE '%.webhook_url') "
    "  AND value LIKE 'fernet:v1:%' "
    "ORDER BY key LIMIT 2"
)
ok = ko = 0
for k, v in cur.fetchall():
    try:
        plain = f.decrypt(v[len(PREFIX):].encode("ascii")).decode("utf-8")
        print(f"[OK]  {k}: ***{len(plain)} chars***")
        del plain
        ok += 1
    except InvalidToken:
        print(f"[KO]  {k}: InvalidToken — key mismatch")
        ko += 1
print(f"[SUMMARY] OK={ok} KO={ko}")
cur.close(); conn.close()
```

Run it inside a disposable Python container so cryptography +
psycopg2 leave no trace on the operator host:

```bash
docker run --rm \
  --add-host=host.docker.internal:host-gateway \
  -v "$(pwd)/drill/<filename>:/d:ro" \
  -v "$(pwd)/drill/fernet_check.py:/fernet_check.py:ro" \
  python:3.12-slim \
  sh -c "pip install --quiet cryptography psycopg2-binary && python /fernet_check.py"
```

A successful drill prints `[OK]` lines for the sample settings and
ends with `[SUMMARY] OK=2 KO=0`. The cleartext values must **never**
appear in the output, in the rendered logs, or in any report — only
the masked length (`***N chars***`).

### 4.8 Total cleanup

When the drill is done, remove every trace from the operator host:

```bash
docker stop mk-drill-pg                       # --rm wipes the container
rm -rf ./drill/<filename>/                    # extracted SQL + key
rm -f  ./drill/fernet_check.py                # ad-hoc script
rm -f  ./drill/drill_psql.{out,err}           # psql output
rm -f  ./drill/<filename>.zip                 # source archive
ls -la ./drill/                               # must show nothing but . and ..
```

Cleaning the source ZIP is not optional: it carries the active
Fernet key, and the NAS still has the original copy if you need to
re-run the drill.

---

## 5. Real recovery (production-bound)

The drill above runs against a disposable container so you can
practise without risk. The **real** recovery replays the dump in the
database of a MediaKeeper container that runs, puts the encryption key
back, then restarts the container.

### 5.1 Have a container that runs

Its image must be the version the backup comes from, or a newer one: an
older one does not know that database, and stops at start.

- **The instance still starts**: restore on it. Its volume keeps the
  profile pictures, which the archive does not hold. Before you go on,
  write down what changed since the backup and will have to be done again
  (section 5.4): afterwards, nothing tells it any more.
- **It no longer starts, or the host is new**: start an empty one with
  `docker compose -f docker-compose.prod.yml up -d`. On the same host,
  keep the old volume: first rename `mk_data` in the compose file, to
  `mk_data_new` for instance, in the `volumes:` of the service and in
  those at the end of the file. On a new host, first put back the compose
  file you kept (section 8). `MK_ADMIN_USERS` above all: without it, an
  administrator who is not called `admin` is refused at sign-in
  (`Account not allowed on the backoffice.`), and an `admin` account is
  created beside theirs.

Wait until `docker ps` shows the container as `healthy`. Pick a moment
when nobody uses it: what is written during the restore is lost.

### 5.2 Replay the dump, put the key back, restart

Only use an archive your own installation made. First copy those of the
backup folder somewhere else: once the instance is back, its next backup
deletes the old ones by the retention policy.

```bash
# From the folder of the archive. Nothing is replaced yet.
rm -f restore/pg_dump.sql restore/secrets/.encryption_key
docker exec mediakeeper mkdir -p /restore
docker exec mediakeeper rm -f /restore/pg_dump.sql
unzip -tq mediakeeper_backup_YYYYMMDD_HHMMSS.zip pg_dump.sql &&
unzip -o mediakeeper_backup_YYYYMMDD_HHMMSS.zip pg_dump.sql -d restore &&
docker cp restore/pg_dump.sql mediakeeper:/restore/pg_dump.sql &&
docker exec mediakeeper awk '/^COPY public.users /{on=1; next} on && /^\\\.$/{print n+0, "accounts in this backup"; exit} on{n++}' /restore/pg_dump.sql
unzip -tq mediakeeper_backup_YYYYMMDD_HHMMSS.zip secrets/.encryption_key &&
unzip -o mediakeeper_backup_YYYYMMDD_HHMMSS.zip secrets/.encryption_key -d restore
```

It says how many accounts the backup holds. If that is not what you
expect, take another archive: `1` is most often an empty installation,
which only has its `admin`. Without that line, the database of the
archive is damaged, or missing.

```bash
# Keeps the database and the key in place, to be able to go back.
before=before-restore-$(date +%Y%m%d-%H%M%S)
docker exec mediakeeper pg_dump -U mediakeeper -d mediakeeper_db \
  --clean --if-exists --no-owner --no-acl -f /restore/before.sql &&
docker cp mediakeeper:/restore/before.sql $before.sql
docker cp mediakeeper:/data/.encryption_key $before.key
```

If `pg_dump` fails there, the database in place is damaged: go on, there
is nothing better to keep.

```bash
# Stops at the first line that fails. The first two check that the dump is whole, and that this image knows its version.
docker exec mediakeeper grep -q "^-- PostgreSQL database dump complete" /restore/pg_dump.sql &&
docker exec mediakeeper sh -c 'version=$(sed -n "/^COPY public.alembic_version /{n;p;}" /restore/pg_dump.sql); [ -n "$version" ] && grep -rqwF "$version" /app/backend/alembic/versions || { echo "This image does not know the database of this backup: use the version it comes from, or a newer one."; false; }' &&
docker exec mediakeeper psql -U mediakeeper -d mediakeeper_db \
  -v ON_ERROR_STOP=1 --single-transaction \
  -c "DROP SCHEMA public CASCADE" -c "CREATE SCHEMA public" -f /restore/pg_dump.sql &&
docker cp restore/secrets/.encryption_key mediakeeper:/data/.encryption_key &&
docker restart mediakeeper
```

The database is emptied first: whatever a newer version added since
the backup would otherwise stay there, and the next start would stop
on it. It all happens in one transaction, so an error changes
nothing. An empty dump, or one cut short, is no error for `psql`: it
would leave the database empty, hence the first command.

An instance started on an empty volume has generated a key of its own,
which cannot read the secrets of the backup: the file is replaced, and
the restart gives it back to the account of the application. If your
deployment sets `MEDIAKEEPER_ENCRYPTION_KEY`, the variable wins over the
file: write the key of the archive there, and run `up -d` instead of the
last two lines. If `unzip` finds no key, the archive holds none: see
section 3, and leave out the `docker cp` line.

At the restart, `alembic upgrade head` does nothing when the dump
matches the image, and applies the missing migrations otherwise.

**To go back to an older version**, leave out the last line: put the
older tag in the compose file and run
`docker compose -f docker-compose.prod.yml up -d` instead. Restarted,
the newer image would migrate the database once more.

**To go back to what was there before the restore**, put the copy in the
place of the dump, then run the last block again:

```bash
docker exec mediakeeper mkdir -p /restore
docker cp before-restore-YYYYMMDD-HHMMSS.sql mediakeeper:/restore/pg_dump.sql
mkdir -p restore/secrets
cp before-restore-YYYYMMDD-HHMMSS.key restore/secrets/.encryption_key
```

### 5.3 Clean up

These files hold your data and your key:

```bash
docker exec mediakeeper rm -rf /restore
rm -rf restore
```

Those named `before-restore` hold them too, and are the only way back:
keep them until the end of section 6.

After a start on an empty volume, the profile pictures are still in the
`avatars` folder of the old one, when you have it:

```bash
# The names of the two volumes: docker volume ls
docker run --rm -v <old_volume>:/from:ro -v <new_volume>:/to \
  --entrypoint cp ghcr.io/keeperd93/mediakeeper:beta -a /from/avatars /to/
```

### 5.4 Afterwards

The application-side restore (`POST /api/backup/restore`) is then
**optional**: it will replay `settings.json`, `preferences.json`,
`scheduler.json`, `watchlist.json` against the database, but the
SQL dump already contains those rows, so this step is redundant
after a full SQL restore. It is mostly useful when you want to
re-apply a *partial* backup (settings-only, etc.) on top of an
otherwise healthy database.

A full database restore takes the accounts back to the date of the
backup. **Before you open the service to your users again**, do once more
what was done since then:

- the passwords changed: the former ones open the accounts again. Start
  with the administrators;
- the accounts disabled, and the end of access brought forward;
- the roles and the rights taken away;
- the addresses and the accounts blocked, or unblocked;
- the Emby user an account is linked to, when it changed.

The administration journal goes back to that date as well: it no longer
tells any of this. While the instance still starts, before the restore,
this keeps a copy of it, as private as the database, to delete once read:

```bash
docker exec mediakeeper psql -U mediakeeper -d mediakeeper_db \
  -c "COPY (SELECT * FROM admin_audit_log ORDER BY id) TO STDOUT CSV HEADER" > admin-journal.csv
```

A person erased since the backup gets their account back, with all it
held. If the backup still holds their deletion request, the purge erases
them again when its delay ends. Otherwise, erase them again yourself,
before anybody creates an account:

1. List who was erased, as far back as the log files go. Only the lines
   dated after the backup count:

   ```bash
   docker exec mediakeeper sh -c 'grep -h "\[GDPR\] purging user_id=" /data/logs/*'
   ```

   An instance started on an empty volume has none of these logs: ask
   the old volume, when you have it.

   ```bash
   docker run --rm -v <old_volume>:/from:ro --entrypoint sh ghcr.io/keeperd93/mediakeeper:beta \
     -c 'grep -h "\[GDPR\] purging user_id=" /from/logs/*'
   ```

2. Turn **Privacy mode** on, in the settings of the portal
   administration, if it is off: turned on later, it would push the
   dates below back.
3. Set the date of these accounts, by their numbers, in place of
   `<number>`. The first command shows whose they are: what follows is
   for good. A number the database does not know is of an account
   created after the backup: there is nothing left to erase.

   ```bash
   docker exec mediakeeper psql -U mediakeeper -d mediakeeper_db \
     -c "SELECT id, username FROM users WHERE id IN (<number>, <number>)"
   ```

   ```bash
   docker exec -i mediakeeper psql -U mediakeeper -d mediakeeper_db <<'SQL'
   UPDATE users SET deletion_requested_at = now(), pending_deletion_at = now()
   WHERE id IN (<number>, <number>);
   SQL
   ```

4. Run **GDPR purge of pending deletions** in **Settings → Scheduler**.

The sign-ins go back to that date too, those signed out since
included. Once the application is up, have everyone sign in again:

```bash
docker exec -i mediakeeper psql -U mediakeeper -d mediakeeper_db <<'SQL'
UPDATE users SET tokens_invalidated_at = now() WHERE is_active;
UPDATE user_profiles SET tokens_invalidated_at = now()
FROM users
WHERE users.id = user_profiles.user_id AND users.is_active AND account_active;
SQL
```

It leaves the accounts that are not in service alone, and needs no
restart.

---

## 6. Post-restore validation checklist

Run through this list after a real recovery, before exposing the
service to users:

- [ ] `alembic_version` matches the migration head expected by the
      currently deployed code.
- [ ] Sample row counts (`users`, `settings`, `scheduler_tasks`)
      are non-zero and consistent with the source instance.
- [ ] At least one Fernet-encrypted setting (an `.api_key` or
      `.webhook_url`) decrypts cleanly through the application.
      A simple smoke test: open the admin settings page and confirm
      the masked secret reads back populated, not empty.
- [ ] Outbound integrations (Emby, OpenSubtitles, Discord webhooks)
      succeed on a test call — that's the canonical proof that the
      Fernet key is right.
- [ ] Scheduled tasks visible in the admin UI list match what the
      source instance had.
- [ ] Passwords, disabled accounts, ends of access, roles, rights,
      blocks and Emby links changed since the backup are changed again,
      and the people erased since are erased again (section 5.4).
- [ ] No errors of the form
      `[ENCRYPTION] Failed to decrypt a value` in the application
      logs after the first few minutes of uptime.
- [ ] Once all of this is right, and only then, the `before-restore`
      files of section 5.2 are deleted: they hold your data and your key.

---

## 7. Troubleshooting

### `scp: subsystem request failed on channel 0`

OpenSSH ≥ 9.0 defaults to SFTP for `scp`, which a stock Synology
sshd does not advertise. Add `-O` (capital O) to force the legacy
SCP transfer:

```bash
scp -O -P <port> <user>@<nas>:<path> .
```

Alternatively, enable SFTP in DSM (Control Panel → File Services →
FTP → SFTP).

### `pg_dump.sql` replay reports schema conflicts

The dump uses `--clean --if-exists`, so it expects the target
database to already exist (which `createdb` covers) but it does
**not** create the database itself. If you see `ERROR: database
"mediakeeper_db" does not exist`, run `createdb -U postgres
mediakeeper_db` first.

If the dump comes from a deployment whose Alembic head is *newer*
than the code currently deployed on the target, the SQL will
introduce columns or tables the application does not know about.
The next start then stops at the migration step, because this code
does not know the dump's revision, and the container exits: deploy
the version the dump came from, or a newer one, before starting it.

### Encrypted settings come back as empty strings

`[ENCRYPTION] Failed to decrypt a value` in the logs means the
Fernet key the application is using does not match the key the
dump was encrypted with. Three common causes:

- The container was not restarted after the key of the backup was put
  in `/data/.encryption_key`, or it still holds the key `entrypoint.sh`
  generated at the first start.
- The key was rotated on the source instance after the backup was
  taken.
- The key file is there but the application cannot use it. On an
  image older than 1.0.0-rc.10 this typically follows a `PUID`
  change, and the log only says
  `[ENCRYPTION] No persistent key found (env/file absent)`: update
  the image, whose entrypoint gives the file back to the `PUID`
  account at every start. Newer images name the cause:
  `[ENCRYPTION] Cannot read the key file` (a symbolic link or a
  read-only mount, left as is: fix its owner by hand) or
  `[ENCRYPTION] A key file exists but holds no key` (put the key
  back from the backup, as in §5).

Recovery for the first two causes: stop the application, replace
`/data/.encryption_key` with the value embedded in the ZIP under
`secrets/.encryption_key`, restart. Encrypted settings recover
transparently without re-running the dump.

### Container locale mismatch

The Postgres image used in the drill defaults to `en_US.utf8`,
whereas production uses `C`. The dump replays cleanly under either
locale because the application uses explicit `LOWER()` casts and
ICU-independent collations, but if you want a 100% production-faithful
drill add `-e LANG=C -e LC_ALL=C` to the `docker run` command.

### Table count differs from an earlier count

`SELECT count(*) FROM information_schema.tables WHERE table_schema =
'public'` includes `alembic_version`. Other counts sometimes leave
it out; a one-row delta between sources is
typically the version table being counted differently, not real
schema drift. Compare actual table names rather than counts when in
doubt.

---

## 8. Operator-side reminders

### Take a backup before every update

The database only migrates forward: a backup made before the update is
the only way back. See [`updating.md`](updating.md).

### Keep a copy on another machine

MediaKeeper writes its backups in one folder and sends them nowhere. If
that folder is lost with the host, so are they: copy the archives to
another machine or disk yourself, and keep that copy private, each one
holds the encryption key.

Keep the compose file with them, filled in as you use it, and the `.env`
file if you have one. No backup holds them: the folders, the
administrators (`MK_ADMIN_USERS`), the reverse proxy and the address of
the site are written only there.

### What this runbook does not cover

- **Incident triage and escalation.** Who decides to roll back,
  who is on call, how the user community is notified — all of
  that lives in [`runbook-incidents.md`](runbook-incidents.md) (see §10).
- **Restoring the database from the interface.** The restore of
  *Settings → Backups* deliberately does not replay `pg_dump.sql`: the
  manual procedure documented here is the supported path.

---

## 9. Tested against

The real recovery of section 5 was played as it is written on 2026-12-28, on
Docker Desktop, with made-up data in every table: a backup of
v1.0.0-rc.10 put on an empty instance of a newer version, on an instance
whose database no longer started, and on an updated instance to go back
to v1.0.0-rc.10. Each time every row came through, and the encrypted
settings could be read.

Its commands changed since, and were played again on 2027-01-02 on a
v1.0.0-rc.11 container, with made-up accounts: a damaged archive and one
of a newer version changed nothing, a good one was restored with its key,
then what was there before was put back.

The drill of section 4 was validated on 2026-05-02 against a real
production-like environment:

- ZIP source: a recent production backup ZIP, generated by the current
  backup pipeline.
- PostgreSQL: `postgres:16` Docker image, same major as production.
- Operator host: Windows 11 + Docker Desktop on WSL2.
- Result: replay completed in ~2 seconds with zero `stderr` output;
  `alembic_version` matched production; the `users` row count matched
  the production snapshot taken the day before; sample encrypted
  settings (`emby.api_key`, `opensubtitles.api_key`) decrypted cleanly
  with the embedded Fernet key.

---

## 10. See also

The decision flow that wraps these restore commands — when to invoke
which path, who to contact, how to triage a live incident — lives in
the dedicated operator runbook:

- [`runbook-incidents.md`](runbook-incidents.md) — incident triage and
  recovery decision flow for the three critical disaster-recovery
  scenarios (database corruption, host loss, bad deployment),
  including operator contacts, post-incident checklist and
  post-mortem template.

That runbook references **back** to the present file for every actual
restore command, so the two documents stay non-redundant: this one
holds the *how*, the incident runbook holds the *when* and *which*.
