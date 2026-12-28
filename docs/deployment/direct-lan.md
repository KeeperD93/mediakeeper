# Deployment — Direct LAN (Mode A)

The simplest deployment path: expose MediaKeeper directly on the local
network, no reverse proxy in front. Recommended for trial setups, home
labs, or teams that already terminate TLS at the firewall.

> **What plain HTTP costs you.** Served without TLS, MediaKeeper carries
> sign-in names and passwords in the clear, readable by anyone who can
> watch the network segment, and the session cookie travels without its
> `Secure` attribute. The application cannot secure the transport by
> itself — that part is yours to bring. Keep this mode for a trial run or
> a segment you trust, and see
> [`../operations/tls-deployment.md`](../operations/tls-deployment.md)
> when you are ready to put TLS in front of it.

This guide starts the container with `docker run`. With the compose file
of the [README](../../README.md), sections 2 to 4 hold too: the variables
go in its `environment:` section.

## 1. Container

Run the published image:

```bash
docker run -d \
  --name mediakeeper \
  -p 8888:8888 \
  -v /srv/mediakeeper/data:/data \
  -v /srv/mediakeeper/media:/media \
  --env-file /etc/mediakeeper.env \
  ghcr.io/keeperd93/mediakeeper:beta
```

Replace `/media` with the path Emby reads the same folder at, and list
it in `MEDIAKEEPER_PATH_ROOTS` ([media folders](README.md#media-folders)).

`/etc/mediakeeper.env` carries your settings. It must exist but can stay
empty: the container generates its secrets on first start and keeps
them in `/data`. After changing it, stop and remove the container
(`docker stop mediakeeper`, then `docker rm mediakeeper`) and run it
again: `docker restart` keeps the old values.

## 2. Environment

Mode A keeps the trust signals empty:

```dotenv
# Direct LAN — no reverse proxy in front
TRUSTED_PROXIES=
FRONTEND_ORIGIN=
COOKIE_SECURE=false
```

Empty `FRONTEND_ORIGIN` opts the chat WebSocket into the auto-derive
guard (Origin compared against the `Host` header). MediaKeeper writes
one WARN line at the first chat connection reminding you to lock this
down once you settle on a permanent hostname.

If you reach the UI over HTTPS via a self-signed certificate or VPN,
flip `COOKIE_SECURE=true` so session cookies stop downgrading.

### Persistent encryption key

On first start the container generates the key that encrypts stored
secrets (integration tokens, Discord URLs…) and keeps it in
`/data/.encryption_key`, on the volume mounted above. To manage it
yourself, set `MEDIAKEEPER_ENCRYPTION_KEY` **before the first start**,
or to the value already in that file: the variable wins over the file,
and secrets stored under another key become unreadable.

```dotenv
MEDIAKEEPER_ENCRYPTION_KEY=<paste your fernet key here>
```

Without the variable or a readable file, MediaKeeper boots on an in-memory
key and the admin UI shows a persistent red banner; values written
under that key become unreadable as soon as the container restarts.

## 3. Verify your setup

After boot, the container logs should show:

```
[startup] deployment mode=A (direct LAN) | TRUSTED_PROXIES=(empty) | FRONTEND_ORIGIN=auto-derived | COOKIE_HTTPS_FLAG=false
```

Then from a client on the same LAN:

```bash
# Health endpoint — must return 200 with security headers.
curl -i http://192.0.2.10:8888/api/health

# Login — must return 200 with Set-Cookie.
curl -i -X POST http://192.0.2.10:8888/api/auth/login \
     -H 'Content-Type: application/json' \
     -d '{"username":"admin","password":"<your-password>"}'
```

The chat WebSocket is reachable at `ws://192.0.2.10:8888/api/portal/chat/ws/<room_id>`.

## 4. When to switch to Mode B

Move to a reverse proxy when any of these become true:

- The service is reachable from the public Internet.
- You want browser-trusted TLS without ad-hoc certificate management.
- Your members want the [web app](../operations/web-app.md) on their
  phones, with its notifications: browsers only allow them over HTTPS.
- You expose a friendly hostname (`mediakeeper.lan`) instead of an IP.
- The Security tab of the settings shows the same address for every
  visitor. On Synology, Docker relays every connection from its
  network gateway, so three wrong passwords block everyone.

The matching guides — [synology-dsm.md](synology-dsm.md),
[nginx-proxy-manager.md](nginx-proxy-manager.md),
[caddy.md](caddy.md), [traefik.md](traefik.md) — share the same Mode B
contract: set `TRUSTED_PROXIES` to the address the proxy connects from,
set `FRONTEND_ORIGIN` to the public origin, and forward the WebSocket
upgrade headers.
