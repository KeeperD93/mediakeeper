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
  backup folder, the languages of the libraries and the keys the phones
  are notified with, unless the server has none it can read;
- how long backups, chat messages and rejected reports are kept, because
  a shorter delay would delete what the current one protects;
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
be put back in place *before* the application boots — otherwise the
encrypted secrets stay unreadable forever.

This runbook fills that gap with a single, reproducible, end-to-end
procedure that has been validated end-to-end on 2026-05-02.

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
- **Read access to the backup source** — typically read-only SSH onto
  the NAS pointing at `BACKUP_PATH`. **Never rely on the NAS being
  writable**; copy the ZIP off it before doing anything.
- **The Fernet key** — embedded in the ZIP under
  `secrets/.encryption_key`, **or** retrievable from the original
  host's `/data/.encryption_key`, **or** held in
  `MEDIAKEEPER_ENCRYPTION_KEY` of the original deployment. Without it,
  encrypted settings will read back as empty strings after restore and
  silently break every external integration.
- **Database password** for the *target* host. The cluster password
  lives in `/data/.pg_password`, generated by `entrypoint.sh` on first
  boot. The dump itself does not carry it (and that's intentional —
  you're restoring data, not reconfiguring authentication).
- **A staging area** that is gitignored and isolated from production.
  In this project, the convention is `drill/` at the repository root
  (already in `.gitignore`).

> ⚠️ **Treat the ZIP as a secret.** It contains the active Fernet
> key. Anyone with the ZIP can decrypt every API key, webhook,
> password and OAuth token stored in `settings`. Do not commit it,
> do not push it to a chat platform, do not paste its contents.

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
practise without risk. The **real** recovery into a freshly bootstrapped
MediaKeeper deployment differs in two important ways:

1. **The Fernet key must land before the application boots.**
   `entrypoint.sh` will generate a brand-new key on first launch if
   `/data/.encryption_key` is missing. That new key cannot decrypt
   anything written under the previous one, so the restore must
   pre-populate the file:

   ```bash
   # On the target host, BEFORE the first `docker compose up -d`.
   # The first command stops here if the archive holds no key.
   unzip -l mediakeeper_backup_YYYYMMDD_HHMMSS.zip secrets/.encryption_key >/dev/null &&
   unzip -p mediakeeper_backup_YYYYMMDD_HHMMSS.zip secrets/.encryption_key \
     | install -m 600 -o <puid> -g <pgid> /dev/stdin /<data-volume>/.encryption_key
   ```

   Equivalently you can set `MEDIAKEEPER_ENCRYPTION_KEY=<value>` in
   the deployment env. Either way, the key must already be there when
   `_load_fernet()` runs for the first time.

2. **The SQL dump replaces the bootstrap schema.** Drop in the SQL
   dump *after* PostgreSQL is up but *before* (or instead of) the
   first `alembic upgrade head` if you want a byte-perfect restore.
   The simplest reliable sequence on the production container is:

   ```bash
   # Container running, application stopped (or in a one-shot mode).
   # The first command stops here if the dump is empty or cut short.
   docker exec mediakeeper grep -q "^-- PostgreSQL database dump complete" /restore/pg_dump.sql &&
   docker exec mediakeeper psql -U mediakeeper -d mediakeeper_db \
     -v ON_ERROR_STOP=1 --single-transaction \
     -c "DROP SCHEMA public CASCADE" -c "CREATE SCHEMA public" -f /restore/pg_dump.sql
   ```

   The database is emptied first: whatever a newer version added since
   the backup would otherwise stay there, and the next start would stop
   on it. It all happens in one transaction, so an error changes
   nothing. An empty dump, or one cut short, is no error for `psql`: it
   would leave the database empty, hence the first command.

   The dump already carries its own `alembic_version` row, so the
   subsequent `alembic upgrade head` at the next normal boot is a
   no-op when the dump matches the current code, and applies missing
   migrations otherwise.

The application-side restore (`POST /api/backup/restore`) is then
**optional**: it will replay `settings.json`, `preferences.json`,
`scheduler.json`, `watchlist.json` against the database, but the
SQL dump already contains those rows, so this step is redundant
after a full SQL restore. It is mostly useful when you want to
re-apply a *partial* backup (settings-only, etc.) on top of an
otherwise healthy database.

A full database restore goes back to the date of the backup: a person
erased since then gets their account back. If the backup still holds
their deletion request, the purge erases them again when its delay
ends. Otherwise no administrator screen schedules a deletion: only
that person can request it again.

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
- [ ] Outbound integrations (Emby, OpenSubtitles, Discord webhooks,
      OAuth providers) succeed on a test call — that's the canonical
      proof that the Fernet key is right.
- [ ] Scheduled tasks visible in the admin UI list match what the
      source instance had.
- [ ] No errors of the form
      `[ENCRYPTION] Failed to decrypt a value` in the application
      logs after the first few minutes of uptime.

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

- The container booted before the key file was placed under
  `/data/.encryption_key`, so `entrypoint.sh` generated a fresh
  key and pinned it.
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

### Deployment is not automatic

There is no continuous-deployment pipeline for MediaKeeper today.
After every merge that changes runtime code, the operator has to:

1. Sync the Windows working tree to the NAS (typically `robocopy`
   from the development host).
2. Rebuild the application image on the NAS
   (`docker compose build && docker compose up -d`).
3. Confirm the new code is actually live — for backup-related
   changes, a quick check is:

   ```bash
   ssh -p <port> <user>@<nas> "docker exec mediakeeper grep -c \
     '_embed_encryption_key' /app/backend/services/backup/create.py"
   ```

   A zero count means the rebuild did not pick up the latest code.

A validation drill once caught this exact failure mode: a change that
flipped `pg_dump=True` by default had been merged on `main` without
the production container being rebuilt, so backups still shipped as
metadata-only ZIPs for several days. Until a CD pipeline is in place,
**operator vigilance after every merge is mandatory.**

### What this runbook does not cover

- **Choosing a target for off-site replication.** The off-site
  target, schedule, retention window and documentation home are
  tracked in private operational notes and only kick in post-v1.0.
  Until then, off-site is intentionally **not configured** — the
  database is considered disposable until the v1.0 wipe.
- **Incident triage and escalation.** Who decides to roll back,
  who is on call, how the user community is notified — all of
  that lives in [`runbook-incidents.md`](runbook-incidents.md) (see §10).
- **Code-level auto-restore via the API.** The current restore
  endpoint deliberately does not replay `pg_dump.sql`. A future
  batch (post-v1.0) may revisit that decision; until then, the
  manual procedure documented here is the supported path.

---

## 9. Tested against

This runbook was validated end-to-end on 2026-05-02 against a real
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

The detailed drill log is kept in the operator's private notes rather
than in this repository, since it lists the exact ZIP filename, commit
hashes and row counts of the production instance it was run against.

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
