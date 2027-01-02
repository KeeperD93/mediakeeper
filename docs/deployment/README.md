# Deployment guides

Pick the guide that matches your reverse-proxy stack. Every guide
keeps to a single page, has a "Verify your setup" section, and
relies on the same three environment variables on the MediaKeeper
side: `TRUSTED_PROXIES`, `FRONTEND_ORIGIN`, `COOKIE_SECURE`. Set them in
the `environment:` section of MediaKeeper's compose file, or in an env
file the deployment loads (`env_file:` in the compose file, or
`docker run --env-file`).

| Stack | Guide | When to pick |
|---|---|---|
| Direct LAN, no proxy | [direct-lan.md](direct-lan.md) | Trial, home lab, VPN-only access |
| Synology DSM | [synology-dsm.md](synology-dsm.md) | NAS-hosted instance, DSM ≥ 7.x |
| Nginx Proxy Manager | [nginx-proxy-manager.md](nginx-proxy-manager.md) | Self-hosters with NPM already in place |
| Caddy | [caddy.md](caddy.md) | Smallest moving parts, automatic Let's Encrypt |
| Traefik | [traefik.md](traefik.md) | Docker Compose stacks driven by labels |

If your stack is not listed, the contract is identical to the others:

1. Forward `X-Forwarded-Proto`, `X-Forwarded-For` and the public
   `Host` (or `X-Forwarded-Host`) to MediaKeeper on port `8888`.
2. Forward the WebSocket `Upgrade` and `Connection` headers (chat
   WebSocket lives at `/api/portal/chat/ws/<room_id>`).
3. List every proxy between the visitor and MediaKeeper in
   `TRUSTED_PROXIES`, a CDN or a tunnel included. List the address
   each one connects from, never a whole LAN range: any device on it
   could then choose the address MediaKeeper records. MediaKeeper reads
   `X-Forwarded-For` from the right and keeps the first address that is
   not a listed proxy, so a proxy behind another one must append to it.
   A proxy on the Docker host connects from the Docker network gateway
   (`docker network inspect <project>_default`), not from `127.0.0.1`.
   Docker can relay other connections to a published port from that
   gateway too (IPv6 visitors, and every visitor on Synology), so
   publish MediaKeeper on the loopback only (`127.0.0.1:8888:8888`).
   After a wrong password, the Security tab of the settings should
   show your own address, not the proxy's.
4. Let an answer take up to 300 seconds (`proxy_read_timeout` in Nginx,
   which gives up after 60 by default). Moving a large file to another
   disk, or making a backup, can take longer than a minute: MediaKeeper
   goes on, but the page no longer knows.
5. Set `FRONTEND_ORIGIN` to the public origin so the chat WebSocket
   guard switches to strict-allowlist mode. Leaving it empty in Mode B
   triggers a one-shot startup WARN reminding you to set it (CORS
   preflights need it even though CSRF auto-derives).

Whatever the stack, keep `/data` on a Docker volume or a local disk:
network shares (NFS, SMB) and host folders under Docker Desktop
(`./data:/data`) ignore ownership changes, and PostgreSQL then refuses
to start. Media folders can stay on a share.

MediaKeeper checks member passwords against Emby, so each wrong try it
lets through also counts on Emby. MediaKeeper blocks a name for 10
minutes after 3 failures in 5 minutes. Emby also locks an account by
itself after a few failures, for about a minute: during that time even
the right password is refused. No setting needs changing.

## First start

There is nothing to configure for a first start. MediaKeeper generates
everything sensitive and keeps it under `/data`: the PostgreSQL password,
the key that signs the sessions and the one that encrypts the stored
secrets. It also creates the `admin` account, whose password is shown
once in the logs and written nowhere else:

```sh
docker compose -f docker-compose.prod.yml logs mediakeeper | grep -A 6 "ADMIN ACCOUNT CREATED"
```

You choose another one at the first sign-in. If you missed it, see
[admin-recovery.md](../operations/admin-recovery.md). A short wizard
follows, for the language, the country and the time zone, Emby and TMDB:
without a free TMDB key, the portal stays empty.

To change a setting later, add its variable to the `environment:` section
of the compose file and run `docker compose -f docker-compose.prod.yml up -d`
again. [`.env.example`](../../.env.example) describes them all. Set `PUID`
and `PGID` to the user and the group that own your media folders on the
host (`id <user>` prints them).

The image runs on `linux/amd64` and `linux/arm64`: a Synology, a Raspberry
Pi or any PC. [updating.md](../operations/updating.md#channels-and-tags)
says which tag to follow.

### Build from source instead

For contributors, or to run the `main` branch, ahead of every release:

```sh
git clone https://github.com/KeeperD93/mediakeeper.git
cd mediakeeper
docker compose up -d
```

This uses `docker-compose.yml`, which builds the image from the clone.
Leave out `-f docker-compose.prod.yml` in the commands of the guides.

## Media folders

Mount each media folder at the path Emby reads it at, the one shown for
the folders of its libraries, and list it in `MEDIAKEEPER_PATH_ROOTS`.
Emby names each file by that path, and MediaKeeper looks for it there.

- **Each library mounted on its own**: between two mounts, even of the same
  disk, Linux copies a file instead of renaming it, and moving a film from
  one library to another takes minutes. Mount the folder that holds them
  all when Emby reads them under one.
- **Writable at the top**: the duplicates you delete wait in a
  [trash](../operations/duplicates-trash.md) there, out of sight of Emby.
- **Under another path**, no duplicate can be deleted: nothing says for
  certain that the file found is the one Emby means. A subtitle is still
  downloaded, and a track removed, when a single file found has the same
  name and the size Emby says. With two of them, or a film replaced since
  Emby last read it, nothing is written. When the library is not mounted
  here, a copy of that name and size is taken for the film.
- **Emby reads them under `/data`**, which MediaKeeper keeps for itself:
  mount the folder of each library on its own
  (`/srv/media/movies:/data/movies`), never the whole on `/data`. The
  names `avatars`, `backups`, `cache`, `logs`, `media-copies` and `pg` are
  taken there.
- **Emby runs on Windows, or reads a share** (`D:\Movies`,
  `\\nas\movies`): no folder can bear that path here. Subtitles work as
  under another path; delete the duplicates in Emby or in the Media
  Manager.

## Backup folder

Backups go to a folder of the host, outside the `mk_data` volume they
protect. Mount it, and name it in `BACKUP_PATH`:

```yaml
volumes:
  - /srv/mediakeeper/backups:/srv/mediakeeper/backups
environment:
  - BACKUP_PATH=/srv/mediakeeper/backups
```

Without it, every backup fails. The folder must be writable by the user of
`PUID` and `PGID`.
[`docker-compose.override.example.yml`](../../docker-compose.override.example.yml)
shows a whole example, media folders included. Automatic backups are off
until you turn on **Automatic backup** in **Settings → Scheduler**. To
restore one: [backup-restore.md](../operations/backup-restore.md).

## What the server receives

MediaKeeper refuses a request larger than 5 MB, or 64 KB from somebody who is
not signed in. Only the files it asks for may be larger: a profile photo
(5 MB), a history to import (200 MB), a backup to restore (512 MB, or
`BACKUP_UPLOAD_MAX_BYTES`), the last two from a signed-in administrator. A
reverse proxy with a lower limit of its own answers first: raise it for the
time of a restore, or restore from the local address.

## Notifications on phones

The portal installs as a web app on Android, iOS and computers, and can notify
its members while it is closed. This takes **HTTPS**, an access to the internet
for the server, and a contact address, for which `FRONTEND_ORIGIN` does. The
steps for your members and yours are in
[web-app.md](../operations/web-app.md).

## A second instance to try things on

A dev or preprod instance usually starts from a copy of the main one's
database, so it inherits its schedule, its access end dates and the phones
registered on it. Tell it that it is a copy, in the `environment:` section of
its own compose file:

```yaml
environment:
  - MK_INSTANCE_ROLE=preprod # or dev, or test
```

Then run `docker compose up -d` again. On its own, that instance no longer
disables an account on Emby, refreshes the library, downloads subtitles,
writes a backup, posts to Discord or notifies the members. It still reads Emby,
so its pages stay up to date.

- The main instance needs nothing: without the variable, or with an empty one,
  an instance is `production`.
- Any other word, a typo included, counts as a test instance.
- It keeps a sign-in of its own, even at the same address as the main instance,
  on another port. Without the variable, both share one there: signing in to
  either signs you out of the other. Setting or changing the variable asks for
  one more sign-in on that instance.
- A banner names the role at the top of the administration, and **Settings →
  Scheduler** shows the tasks that do not start on their own, with their
  settings locked. **Run now** still works on them, after a confirmation, and
  then acts for real. The Discord announcements are held back too, but that
  screen never lists them.
- A request made there stays approved once its title has arrived: marking it
  available notifies the member, so that task waits for you too.
- The daily summary a member picked for their phone does not leave that instance on
  its own either, nor do the grouped notifications a restart left waiting.
- A trophy, a new level and the warnings about a sign-in stay on the bell there,
  whoever they are for: try those three on the main instance.
- What somebody does on the copy is real too: disabling an account, deleting a
  file, or a message that notifies a member's phone. Mount the media read-only
  and give the copy a backup folder of its own.
- The alerts of [`MK_DISCORD_ALERT_WEBHOOK`](../operations/monitoring.md) keep
  going out: leave it empty on the copy if you do not want them.

The TLS deployment guide at [../operations/tls-deployment.md](../operations/tls-deployment.md)
covers cross-cutting concerns (HSTS, Secure cookies, CSP mode) that
apply across every stack.
