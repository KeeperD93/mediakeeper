# Runtime monitoring — webhook alerts

MediaKeeper can push runtime alerts to a webhook when something
critical happens inside the container. The feature is fully **opt-in**:
without configuration nothing is sent.

This document explains what is reported, how to enable it, when an
outage is announced and how to troubleshoot delivery problems.

---

## 1. What gets reported

Nine categories of incidents are pushed to the webhook. A task or a loop
that keeps failing is announced once, and never hides another one that
fails meanwhile (section 4).

| Category | When it fires | Severity |
|---|---|---|
| `db_unavailable` | The internal liveness probe failed twice in a row (~10 minutes) | Critical |
| `db_recovered` | The probe succeeded after a previous outage | Recovery |
| `scheduler_task_crashed` | A scheduler handler raised an unhandled exception (including an automatic backup missing a part other than its log files) | Critical |
| `background_loop_crashed` | A supervised background loop (`scheduler`, `library_cache`, `health_monitor`, …) crashed and is being restarted, or steps of the hourly pass over the libraries failed: `step` names them, the others still run, but for two that wait when `repair_recreated_items` is one of them | Critical |
| `backup_failed` | `pg_dump` returned a non-zero exit code while building a backup, manual or automatic | Warning |
| `pool_saturated` | The async DB connection pool stayed at full capacity for two consecutive checks (~10 minutes) | Warning |
| `emby_unavailable` | Emby was asked twice in a row (~10 minutes) and could not be used: `reason` says whether it does not answer, refuses the API key or answers with an error | Critical |
| `emby_recovered` | Emby can be used again after a previous outage | Recovery |
| `disk_nearly_full` | Less than 2 GB left on the disk that holds the data (`data`) or the backups (`backups`). `holds` names them, and one disk that holds both makes one alert | Critical |

A task, or the hourly pass over the libraries, that fails while the
database or Emby is away sends no alert of its own: the outage has one
already. A backup that fails while Emby is away is still announced, since
it asks Emby nothing. When the database answers but refuses to write, as
on a full disk, a single `scheduler_task_crashed` says that none of the
tasks can start.

Out of scope on purpose:

- Out-of-memory kills — the kernel terminates the process and Docker
  restarts it; an alert sent from inside a dying process is unreliable.
- Login failures, intrusion attempts and other security events — these
  belong to the security pipeline, not the runtime monitor.
- Business-level events (new request, new media, new issue) — those
  already use the configurable Discord channel exposed in the admin UI.

---

## 2. Enable the webhook

1. Create a webhook in a Discord text channel. MediaKeeper only posts to
   Discord webhook URLs (`https://discord.com/api/webhooks/...`); any
   other URL is refused before sending.
2. Set `MK_DISCORD_ALERT_WEBHOOK` to the webhook URL in the
   `environment:` section of MediaKeeper's compose file (or an env file
   the deployment loads). An empty value disables the feature.
3. Run `docker compose up -d` again
   (`docker compose -f docker-compose.prod.yml up -d` for a quickstart
   install): it recreates the container with the new value. A
   `docker run` install stops, removes and runs the container again.

`docker-compose.override.example.yml` ships a commented example next to
`BACKUP_PATH`. `.env.example` lists the variable under Monitoring.

A running container keeps the environment it was created with: rotating
the URL means changing the variable and recreating the container, as in
step 3.

> ⚠️ The webhook URL is a secret. Treat it as you would an API token:
> never commit it to the repository, never paste it in screenshots and
> never include it in support tickets. Rotate it if it leaks.

---

## 3. Payload format

Each alert is delivered as a Discord embed:

- `title` — human label of the category (e.g. `Database unavailable`).
- `color` — semantic color: red for critical, yellow for warning, green
  for recovery.
- `timestamp` — ISO-8601 UTC at the moment the alert was emitted.
- `fields` — small bag of context: app version, plus a few caller-
  provided keys (task name, type of the error, `consecutive_failures`,
  `checked_out`, …). Values longer than 1 KB are truncated.

The payload never contains DB credentials, webhook URLs, request
bodies or anything else that would be unsafe to publish in a chat
channel. An error is named by its type alone, `ConnectError` for example:
its message can hold a path or a query, and stays in the application log.

---

## 4. One alert per outage

A scheduled task that fails is tried again after 5, 15, then every 30
minutes. Only the first failure is announced: the next ones stay silent
until the task works again, and a failure after that is a new outage.
Each task counts on its own, and so do the background loops, the steps
of the hourly pass over the libraries, `pg_dump` and the connection pool.
Steps that fail in the same pass share one alert. A loop that crashes at
each restart is announced once, until it has run for half an hour. The
outage of a task you switch off ends there.

On top of that, two alerts about the same thing are always at least 30
minutes apart (the debounce). A task that recovers and fails again
within that time is announced by the first try that fails after it.

Nothing announces the end of an outage, except for the database and
Emby: the scheduler page shows the state of each task, and says why when
Emby is away. A disk is announced again once it had more than 3 GB left
in between.

What was announced is kept in memory, per process, and lost on restart:
restarting in the middle of an outage sends one more alert for each
thing still failing. This is intentional:

- A container restart is itself a strong operational signal, and the
  alert then says that the outage outlived it.
- The typical container uptime exceeds the debounce window, so the
  trade-off is acceptable.
- Avoiding persistent storage keeps the alert path completely
  independent of the database — which is what makes it possible to
  alert on database outages.

An outage of Emby is the exception: the database remembers that it was
announced. Restarting during it sends no second alert, and its end is
announced even when the restart is what ended it. An outage of the
database that ends with a restart has no `db_recovered`.

If you need to test the chain repeatedly, restart the container between
tries to clear the debounce state.

---

## 5. Troubleshooting

### No alert arrives during a known incident

1. Confirm `MK_DISCORD_ALERT_WEBHOOK` is set and not empty inside the
   container: `docker exec mediakeeper printenv MK_DISCORD_ALERT_WEBHOOK`
   should print the URL.
2. Look for an earlier alert about the same task or loop: an outage is
   announced once, and two alerts about the same thing are 30 minutes
   apart. Restart the container to clear state for an end-to-end test.
3. Look for `mediakeeper.monitoring` lines in the application log. A
   delivery failure is logged as a warning.
4. Check the URL: only Discord webhooks over https (`discord.com` or
   `discordapp.com`, path `/api/webhooks/`) are accepted. A
   `[monitoring] webhook rejected delivery` line with no `[discord]` line
   just before it means MediaKeeper refused the URL itself.

### The webhook is being spammed

Each outage is announced once, so the same task coming back means it
recovers and fails again. If its row on the scheduler page says it never
recovered:

1. Check whether multiple containers share the same webhook URL — each
   container keeps its own state.
2. Confirm the container did not restart between alerts.
3. Inspect the log for repeated `[health_monitor]` warnings; an
   intermittent DB issue can legitimately fire `db_unavailable` then
   `db_recovered` repeatedly.

### The webhook URL is down

A 5-second limit covers each delivery: a failure is logged as a warning
and never triggers a second alert, and only an HTTP 429 is retried once
within that limit. The failed attempt still starts the 30-minute
debounce. After it, a task, a loop or `pg_dump` that fails again sends
the alert again, until one is delivered. So do the database and Emby, at
each check, for their outage as for its end: the last message in the
channel is the true one.

---

## 6. Smoke test

There is no built-in test endpoint (the webhook is purposely sealed
inside the runtime layer to avoid an authenticated path that would let
an attacker probe arbitrary URLs). The simplest end-to-end check is:

1. Set `MK_DISCORD_ALERT_WEBHOOK` to a webhook you own.
2. Stop PostgreSQL inside the container, at a time when nobody uses it:
   the pages stop answering.

   ```bash
   docker exec mediakeeper su - postgres -c \
     "/usr/lib/postgresql/16/bin/pg_ctl -D /data/pg stop -m fast"
   ```

3. Within ~10 minutes (`WATCH_INTERVAL_SEC` × `FAILURES_BEFORE_ALERT`)
   a `Database unavailable` alert lands in the channel.
4. Start PostgreSQL again. A `Database recovered` alert lands within
   five minutes.

   ```bash
   docker exec mediakeeper su - postgres -c \
     "/usr/lib/postgresql/16/bin/pg_ctl -D /data/pg -l /tmp/postgresql.log -w start"
   ```

If you do not see either alert, follow the troubleshooting checklist
above.

---

## See also

- [`backup-restore.md`](backup-restore.md) — operator restore runbook.
- [`runbook-incidents.md`](runbook-incidents.md) — incident response
  playbooks; the alert categories above map onto its decision tree.
