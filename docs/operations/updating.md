# Updating MediaKeeper

This guide explains how to update an existing MediaKeeper installation, switch between the stable and pre-release channels, and roll back if a release misbehaves. It targets self-hosters running the published image (`ghcr.io/keeperd93/mediakeeper`); source-built deployments follow the same shape, replacing the pull step with a rebuild.

> [!NOTE]
> The database, configuration and uploads live under `/data/` (or the volume you mounted there), and an update leaves them in place. Database migrations run automatically at boot via `alembic upgrade head`, and only go forward: a backup taken before the update is the only way back.

## Channels and tags

MediaKeeper publishes four kinds of image tags:

| Tag       | What it points to                                               | When it moves            |
| --------- | --------------------------------------------------------------- | ------------------------ |
| `:latest` | the most recent **stable** release (`vX.Y.Z` with no hyphen)    | each stable release      |
| `:beta`   | the most recent **pre-release** (`vX.Y.Z-rc.N`, `-beta.N`, ...) | each pre-release         |
| `:vX.Y.Z` | exactly that release                                            | immutable, never moves   |
| `:X.Y`    | the latest patch of the `X.Y` minor series (e.g. `:1.0`)        | each patch on that minor |

No stable release is out yet: until v1.0.0, `:latest` and `:X.Y` do not exist, and `docker-compose.prod.yml` follows `:beta`.

Choose your channel once, then update by pulling the same tag.

## New-version notice

When a newer release is published, the admin sidebar shows a card above the version number, which moves until you open it; clicking it opens the release notes on GitHub. A stable install is told about newer stable releases only; a pre-release install (`-rc.N`, `-beta.N`) also hears about newer pre-releases.

The server sends one anonymous request to the public GitHub releases API, at most once every six hours and only while an admin has the interface open. No instance identifier, account, usage data or version number is sent; GitHub only sees the server's public IP address, as with any web request.

To turn it off, use **Settings → General → Updates**, or set `MK_DISABLE_UPDATE_CHECK=true` to disable it for the whole deployment (the admin switch then shows as locked).

## Updating a running instance

The published image is consumed via `docker-compose.prod.yml`. The procedure is identical regardless of which floating tag you follow.

Before every update, take a backup:

1. In **Settings → Backups**, tick every component, **Full database (PostgreSQL dump)** included, then click **Create backup now**.
2. Check that the message does not name a missing part, and copy the archive out of the server. It holds your encryption key: keep it somewhere private.

If it fails, backups have no folder yet, or one MediaKeeper cannot write in: see [Backup folder](../deployment/README.md#backup-folder).

Read the notes of the [release](https://github.com/KeeperD93/mediakeeper/releases) too. When an update asks something of you, before or after it, they open with **Action required**. The changelog page of the administration shows the same points under **To do first**.

```sh
# 1. Pull the latest image for your channel
docker compose -f docker-compose.prod.yml pull

# 2. Re-create the container on top of the new image
docker compose -f docker-compose.prod.yml up -d

# 3. Watch the boot logs to confirm migrations applied cleanly
docker compose -f docker-compose.prod.yml logs -f --tail=200 mediakeeper
```

The new container reuses your existing `mk_data` volume, so settings, accounts, achievements, requests, and uploads are preserved. The startup runs Alembic migrations automatically; wait for `>> Applying Alembic migrations...` to be followed by `>> Starting MediaKeeper...` before you stop tailing the logs. If a migration fails, the container stops there, says `Alembic migrations failed`, and starts again, over and over: stop it with `docker compose -f docker-compose.prod.yml stop`. Nothing was written to the database, however many `Running upgrade` lines the log shows: put the previous version back, without restoring anything.

### Pinning an exact version

If you prefer reproducible upgrades, edit `docker-compose.prod.yml` and replace the floating tag with an immutable one:

```yaml
services:
  mediakeeper:
    image: ghcr.io/keeperd93/mediakeeper:v1.0.0 # pinned, immutable
```

Then run the same `pull` + `up -d` cycle. Future updates only happen when you change the pinned tag yourself.

## Switching channels

To move from stable to pre-release (or back):

```sh
# Edit docker-compose.prod.yml and change the image tag
#   ghcr.io/keeperd93/mediakeeper:latest  →  ghcr.io/keeperd93/mediakeeper:beta

docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
```

**Caveats when moving to `:beta`:**

- Pre-releases may ship database migrations not yet present on stable. Once you have run a `:beta` build, **rolling back to `:latest` is only safe if the stable release contains the same migration**, which is not guaranteed. Take a `:beta`-channel upgrade as a one-way step until the next stable catches up.
- Pre-release features are tested but not yet promoted to stable. Expect cosmetic or behavioural changes before the next stable release.

## Rolling back

If a release misbehaves, roll back to the previous immutable tag:

```sh
# 1. Identify the previous version you were running. Releases are listed at:
#    https://github.com/KeeperD93/mediakeeper/releases

# 2. Edit docker-compose.prod.yml and pin to that exact tag, e.g.:
#    image: ghcr.io/keeperd93/mediakeeper:v1.0.0-rc.10

# 3. Pull + re-create
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d
```

> [!WARNING]
> **The image alone does not bring the database back.** Migrations are forward-only by design: if the update ran one, the older image does not know the database any more and stops at start, with `Can't locate revision` in its log. Restore the backup taken **before** the upgrade you are rolling back from. Section 5 of [`backup-restore.md`](backup-restore.md) gives the commands, and does it before step 3.

An older version may not read the sign-ins of a newer one: everyone then signs in again, once.

The files in the [trash](duplicates-trash.md) stay where they are: a version that knows nothing of it neither shows nor empties it, and their place stays taken.

It also cleans up the backups by its own rule, from the first one it makes: copy those you may need out of the folder before you roll back.

## What the release artifacts look like

Every published release produces:

- A multi-arch Docker image (`linux/amd64` + `linux/arm64`) pushed to GHCR: a pre-release under its own tag and `:beta`, a stable release under its own tag, `:X.Y` and `:latest`.
- A GitHub Release marked **Pre-release** for `-rc` / `-beta` tags, otherwise **Latest** for stable.
- A release notes body extracted from `CHANGELOG_EN.md` and `CHANGELOG_PORTAL_EN.md`, listing admin app changes and Portal changes side by side.

The full release notes for the version you are pulling are visible at <https://github.com/KeeperD93/mediakeeper/releases>.

### What is checked before an image goes online

On each architecture, the image itself, not a copy built later:

- is installed on an empty volume, with `docker-compose.prod.yml`, up to the first sign-in;
- replaces the previous release on a volume filled with made-up accounts, requests, lists, messages and settings, all of which must still be there; once more with the container killed halfway through the update;
- is refused when it holds a critical or high vulnerability that has a fix, or when it could not be scanned. An image already online can be scanned again at any time, by hand (`image-scan.yml`).

These checks run without a media server, on made-up data: keep taking a backup before you update.

## Updating a source-built deployment

If you cloned the repository and run `docker compose up -d` (with `build: .` from `docker-compose.yml`), take a backup as above, then update with:

```sh
git pull origin main
docker compose build mediakeeper
docker compose up -d
```

Migrations apply automatically the same way. This path always gives you the latest `main` branch, which is **ahead of every published release**: it may contain features that have not yet been tagged and shipped through the release pipeline.
