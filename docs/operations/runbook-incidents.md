# Incident response runbook

> **Audience.** This runbook is for the operator on the keyboard at 3 a.m.
> when the application is on fire. It assumes you have shell access to the
> deployment host, your compose file, and the most recent backup ZIP
> within reach.
>
> **Scope.** Three critical disaster-recovery scenarios:
> (1) database corruption, (2) loss or theft of the host running the
> application, (3) a bad deployment that needs to be rolled back.
>
> **Out of scope.** Restore *commands* (those live in
> [`backup-restore.md`](backup-restore.md), already validated end-to-end).
> Vulnerability disclosure (see [`SECURITY.md`](../../SECURITY.md)).
> Off-site copies: MediaKeeper makes none by itself, see
> [`backup-restore.md` §8](backup-restore.md).

---

## 1. Quick triage (≤ 30 seconds)

When something is clearly broken, ask three questions before doing
anything else. The answers route you to the right scenario; do not
mix scenarios.

```
                ┌──────────────────────────────────┐
                │ Is the host reachable at all?    │
                │ (SSH OK, DSM/control panel OK,   │
                │  ping OK)                        │
                └──────────────────────────────────┘
                       │                    │
                      YES                   NO
                       │                    │
                       ▼                    ▼
        ┌──────────────────────┐   ┌─────────────────────┐
        │ Did the symptoms     │   │ Go to §3 — Host     │
        │ start right after an │   │ loss / theft.       │
        │ update?              │   └─────────────────────┘
        └──────────────────────┘
            │             │
           YES            NO
            │             │
            ▼             ▼
  ┌─────────────────┐  ┌──────────────────────┐
  │ Go to §4 — Bad  │  │ Go to §2 — Database  │
  │ deployment.     │  │ corruption / loss.   │
  └─────────────────┘  └──────────────────────┘
```

**Common pre-requisites for any scenario** (gather before acting):

- A terminal on the operator host with `unzip`, `ssh`/`scp`, and Docker
  available (see [`backup-restore.md` §3](backup-restore.md)).
- The most recent backup ZIP (`mediakeeper_backup_*.zip`) located and
  copied off the production host.
- A scratch buffer for the incident timeline — a plain text file works.
  Start it now; you will need it for the post-mortem (§5.3).

> ⚠️ **Do not loop on auto-restart.** If the application container is
> in a restart loop, stop it before investigating. Repeated boot
> attempts on a corrupted database can extend the damage.

---

## 2. Scenario — Database corruption or loss

### 2.1 Symptoms

- Application container fails to boot (non-zero exit code in `docker ps -a`),
  or restarts in a loop.
- `alembic upgrade head` errors with schema-level messages.
- `[ENCRYPTION] Failed to decrypt a value` floods the logs.
- `/api/health` answers 503 for good and Docker calls the container
  **unhealthy**: the schema is incomplete, and the application stays closed.
- `/api/health` answers 200 but says `"database": "error"`: PostgreSQL
  stopped after the start. Docker still calls the container healthy.
- `psql: FATAL: database "mediakeeper_db" does not exist` or
  `relation "users" does not exist`.

If the database itself looks healthy (`/api/health` says
`"database": "ok"`), a flood of `[ENCRYPTION] Failed to decrypt a value`
points to the encryption key, not to corruption: read
[`backup-restore.md` §7](backup-restore.md) before restoring anything.

### 2.2 Immediate mitigation

1. **Stop the container** (no auto-restart loop):
   ```bash
   docker stop mediakeeper
   ```
2. **Snapshot the logs** before they roll over:
   ```bash
   docker logs --tail 500 mediakeeper > incident-logs.txt
   ```
3. **Identify the most recent valid backup ZIP**. Check the manifest
   first (does not extract the secret material):
   ```bash
   unzip -p <backup>.zip manifest.json | jq '.version, .components.pg_dump, .failed, .encryption_key.status'
   ```
   Expect `"1.1"`, `true`, `[]` (or `["logs"]`) and `"included"`. On an
   older archive `.failed` prints `null`: check that
   `unzip -l <backup>.zip` lists `pg_dump.sql`. If any of those are
   wrong, pick the previous ZIP and try again.

### 2.3 Recovery procedure

The full step-by-step recovery commands are documented in
[`backup-restore.md` §3 → §5](backup-restore.md). Do **not** improvise
a parallel procedure here.

The two paths:

- **Practice run on a disposable container** — use
  [`backup-restore.md` §4](backup-restore.md). Recommended whenever you
  are not sure the ZIP is intact.
- **Real recovery into production** — use
  [`backup-restore.md` section 5](backup-restore.md). It needs a container that
  runs: start yours again if it still starts, or an empty one on another
  volume, as its first step says.

### 2.4 Post-recovery validation

Run the checklist in [`backup-restore.md` §6](backup-restore.md). It
covers the Alembic version, row counts, Fernet decryption smoke test,
outbound integrations, and absence of decryption errors in the
post-recovery logs.

---

## 3. Scenario — Host loss or theft (full wipe)

### 3.1 Symptoms

- The deployment host is unreachable on every channel
  (SSH timeout, ICMP timeout, control panel down, no power).
- The storage layer reports a degraded or missing array
  (RAID failed, drives missing).
- The host has been physically removed (theft, hardware confiscation,
  fire, water damage).

### 3.2 Immediate mitigation

1. **Confirm the loss is real.** Distinguish a network outage from an
   actual host failure. Try a second route (mobile network, neighbour
   Wi-Fi, console access) before declaring loss.
2. **If theft is confirmed**, rotate the credentials of any external
   account that could be reached from the stolen host (Emby admin
   password, third-party API keys configured in the application).
   These rotations happen on the upstream services, not in
   MediaKeeper.
3. **Look for a copy of the backups on another machine.**

> ⚠️ **MediaKeeper sends its backups nowhere.** Copying them to another
> machine is up to you, see [`backup-restore.md` section 8](backup-restore.md).
> If the host is gone and the only ZIPs were on it, the data is **not
> recoverable**. Be transparent with the affected users.

### 3.3 Recovery procedure (only if an off-site copy exists)

If — and only if — a ZIP from an off-site target is available:

1. Provision a new host (replacement NAS, temporary Docker server,
   spare hardware) and install MediaKeeper on it as
   [`README.md`](../../README.md) says, with the compose file you kept
   beside the backups. Without that file, set again the folders, the
   proxy and `MK_ADMIN_USERS`, when your administrator is not called
   `admin`, before the first start.
2. Retrieve the most recent off-site ZIP onto the new host, treat it
   as a secret (see
   [`backup-restore.md` §3 warning](backup-restore.md)).
3. Run the *real* recovery flow from
   [`backup-restore.md` §5](backup-restore.md), not the drill flow.
4. Update the URL or DNS pointing at the application so users land on
   the new instance.

If no off-site copy exists, document the loss in the incident file,
move directly to §5.3 (post-mortem) and recreate a fresh deployment
from `README.md` with an empty database.

### 3.4 Post-recovery validation

[`backup-restore.md` §6](backup-restore.md) plus one host-specific
check: confirm the new endpoint is announced to users, that the new host
reaches Emby, and that `FRONTEND_ORIGIN` and `TRUSTED_PROXIES` match the
new address and its proxy, when you set them.

---

## 4. Scenario — Bad deployment / failed rollout

### 4.1 Symptoms

- Right after an update or a `docker compose up -d`:
  `/api/health` answers 503, or nothing at all.
- The frontend renders blank or shows a JS error referencing a route
  that no longer exists.
- `alembic upgrade head` fails at boot, and the container exits:
  `Alembic migrations failed — aborting` in the logs. The shipped
  compose file starts it again and again: stop it while you decide.
- The migrations passed but a table is missing (`Incomplete DB schema`
  in the logs): with `MK_DB_SCHEMA_MODE=validate`, the application stays
  closed.
- A user-facing feature regressed visibly.
- A partial restore was run without putting the encryption key
  back: a restore never writes it (see
  [`backup-restore.md` §1](backup-restore.md)).

### 4.2 Immediate mitigation

1. **Read the logs first** — the failure mode tells you whether code
   alone broke or whether a migration ran:
   ```bash
   docker logs --tail 200 mediakeeper
   ```
2. **Identify the version you ran before**, in the list of
   [releases](https://github.com/KeeperD93/mediakeeper/releases). On a
   source-built deployment, look for the last known-good commit with
   `git log --oneline origin/main`.
3. **Decide between three rollback paths** before touching anything
   else. Look at how the first start after the update ends. If it ends
   with `Alembic migrations failed`, nothing was written, however many
   `Running upgrade` lines it shows: this is Case A. Unless it says
   `Can't locate revision`: this image is older than the database. Put
   the newer one back, or go to Case B. If it goes on to `Starting
   MediaKeeper`, each `Running upgrade` line is a migration that ran:
   - **Case A — code only.** No migration ran. Re-deploy the previous
     version.
   - **Case B — code + database.** A migration ran: the previous version
     does not know that database, and stops at start. Requires a backup
     ZIP taken *before* the deployment.
   - **Case C — non-recoverable without backup.** A migration ran and
     no pre-deployment ZIP exists. Stop, escalate to section 5.1, and weigh
     whether to restore from the most recent ZIP (accepting data loss)
     or to wait for a fix.

### 4.3 Rollback procedure

**Case A — code only:**

```bash
# In docker-compose.prod.yml, pin the previous version:
#   image: ghcr.io/keeperd93/mediakeeper:<previous-tag>
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d

# On a source-built deployment instead:
git checkout <last-good-commit>
docker compose build && docker compose up -d
```

An older version cleans up the backups by its own rule: first copy those
you may need out of the folder.

**Case B — code + database:**

1. Follow [`backup-restore.md` section 5](backup-restore.md) with the
   pre-deployment ZIP, up to its last line (`docker restart`).
2. In place of that line, roll back the code as in Case A: the start
   that follows finds the database of its own version, and migrates
   nothing.

If the new version does not even start, begin with Case A on an empty
volume, then restore there: section 5 says how.

**Case C — non-recoverable without backup:**

Document the situation, notify affected users transparently, and
choose between two equally lossy options:

- Restore the most recent ZIP available (accepts the data loss
  between the ZIP and the failed deployment).
- Keep the new version until a release fixes it (accepts the
  time-to-fix as user-facing downtime).

### 4.4 Post-recovery validation

- `/api/health` returns 200 and says `"database": "ok"`.
- Admin login works and the affected feature behaves as before.
- For Case B: `alembic_version` matches the code being deployed.
- No `[ENCRYPTION] Failed to decrypt a value` lines in the post-restart
  logs.
- Spot-check one outbound integration (Emby session list, an
  OpenSubtitles search, or a Discord webhook) to confirm encrypted
  settings decrypted cleanly.

---

## 5. Common procedures

### 5.1 Operator contacts and ownership

Fill in your own deployment specifics. Keep this section in a private
copy if it carries personal data; the public template uses
placeholders only.

| Role | Contact | Notes |
|---|---|---|
| Primary operator | `<OPERATOR_NAME>` / `<OPERATOR_EMAIL>` / `<OPERATOR_PHONE>` | First point of contact at any hour. |
| Secondary operator | `<SECONDARY_OPERATOR>` | Optional — covers the primary's absence. |
| Hosting provider support | `<HOST_PROVIDER_SUPPORT>` | Vendor support line for the host (NAS vendor, hosting vendor, etc.). |
| Network / ISP support | `<ISP_SUPPORT>` | Useful in §3 to distinguish a host outage from a network outage. |
| User community channel | `<USER_NOTIFICATION_CHANNEL>` | Where you tell users an incident is in progress. |
| Security disclosure | See [`SECURITY.md`](../../SECURITY.md) | Use the SECURITY policy for vulnerability reports, not this runbook. |

### 5.2 Post-incident checklist

Run through this once the application is stable again:

- [ ] All checks in §2.4 / §3.4 / §4.4 (whichever applies) green.
- [ ] Incident timeline written down while still fresh
      (use the scratch buffer started in §1).
- [ ] Users notified of the resolution on
      `<USER_NOTIFICATION_CHANNEL>`.
- [ ] Any rotated credential (§3.2) re-injected into the application
      via the admin settings.
- [ ] If a backup was used, verify the next scheduled backup runs
      and produces a fresh ZIP.
- [ ] If a deployment was rolled back (§4), open a follow-up issue or
      task to address the root cause before re-attempting the
      deployment.
- [ ] Schedule the post-mortem within seven days (§5.3).

### 5.3 Post-mortem template

Filled post-mortems are kept **private** to avoid leaking user data
and operational details. The template below is the public skeleton;
copy it into your private notes.

```markdown
# Post-mortem — <incident-id>

## Timeline (UTC, ISO 8601)
- YYYY-MM-DDTHH:MM:SSZ — Symptom first observed.
- YYYY-MM-DDTHH:MM:SSZ — Operator paged / noticed.
- YYYY-MM-DDTHH:MM:SSZ — Mitigation started.
- YYYY-MM-DDTHH:MM:SSZ — Service restored.
- YYYY-MM-DDTHH:MM:SSZ — Confirmation (post-recovery checks green).

## Scenario
Pick one: §2 DB corruption / §3 host loss / §4 bad deployment.

## Root cause
What actually broke and why.

## Impact
- Duration of degraded service:
- Users affected:
- Data loss (rows, time window):

## Fix
What was done to restore service. Reference §X.Y of this runbook.

## Prevention
What should change so the same incident does not recur. Concrete
follow-ups, not vague intentions.
```

---

## 6. Out of scope

The following situations exist but are *not* covered by this runbook;
they each have their own home.

- **Vulnerability disclosure or active exploitation.** Use
  [`SECURITY.md`](../../SECURITY.md). Do not improvise public
  communication during an exploitation event; coordinate with the
  disclosure channel.
- **User account compromise** without server-side compromise. Change
  the password in Emby, then use **Force MediaKeeper logout** in the
  Security tab of the member, under **Users**; if the breach was
  caused by a flaw in MediaKeeper, route the report through
  [`SECURITY.md`](../../SECURITY.md).
- **Performance incidents** (slowness without crash). Outside the
  three DR scenarios this runbook covers; [`monitoring.md`](monitoring.md)
  lists what MediaKeeper reports by itself.

---

## 7. See also

- [`backup-restore.md`](backup-restore.md) — operator restore
  procedure, validated end-to-end. Centrally referenced from §2, §3
  and §4 of this runbook.
- [`SECURITY.md`](../../SECURITY.md) — vulnerability disclosure
  policy, supported versions, scope and safe-harbour.
- [`CONTRIBUTING.md`](../../CONTRIBUTING.md) — project structure
  overview, coding conventions and contributor workflow.
- [`README.md`](../../README.md) — how to install a fresh deployment,
  for a recovery on a new host.
