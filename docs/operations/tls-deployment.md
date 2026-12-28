# TLS deployment — operator guide

MediaKeeper ships as a single container that listens on plain HTTP at
port `8888`. Production deployments are expected to terminate TLS in
front of the container with a reverse proxy. This guide walks through
that deployment: how to configure the proxy, how to make MediaKeeper
trust it, and how to verify the result.

The application emits security headers (CSP, HSTS, X-Frame-Options,
etc.) by itself, so a proxy that only forwards traffic without setting
its own headers is sufficient. Cookie `Secure` flags and the real
client IP are activated automatically once MediaKeeper recognises
the proxy as trusted.

---

## 1. Prerequisites

- A DNS name pointing at the host running the container. Throughout
  this guide we use `mediakeeper.example.com` as a placeholder —
  replace it with the name you actually own.
- The MediaKeeper container reachable from the proxy on port `8888`
  (published on the loopback, or over a shared Docker network).
- A TLS certificate. Two paths are documented below:
  - automatic Let's Encrypt issuance (Caddy or Nginx with certbot);
  - a self-signed certificate for purely local LAN use.

> ⚠️ The container must **not** be exposed directly on a public
> interface. Always put it behind a TLS-terminating proxy when the
> network is reachable from outside the trusted LAN.

---

## 2. Reverse-proxy configuration

The two examples below are interchangeable — pick whichever you are
most comfortable operating. Both produce the same observable behaviour
on MediaKeeper's side.

### 2.1 Caddy (Let's Encrypt automatic)

```caddy
mediakeeper.example.com {
    encode gzip
    reverse_proxy 127.0.0.1:8888
}
```

Caddy provisions a Let's Encrypt certificate on first start, redirects
HTTP → HTTPS and renews the certificate transparently. When Caddy runs
as a container, point it at `mediakeeper:8888` on a network shared with
MediaKeeper instead of `127.0.0.1:8888`, and list its own IP (section 3).

### 2.2 Nginx (Let's Encrypt via certbot)

```nginx
# Close the upstream connection unless the client asks for a WebSocket.
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}

server {
    listen 80;
    server_name mediakeeper.example.com;
    location / {
        return 301 https://$host$request_uri;
    }
}

server {
    listen 443 ssl http2;
    server_name mediakeeper.example.com;

    ssl_certificate     /etc/letsencrypt/live/mediakeeper.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/mediakeeper.example.com/privkey.pem;

    location / {
        proxy_pass         http://127.0.0.1:8888;
        proxy_http_version 1.1;
        proxy_set_header   Upgrade           $http_upgrade;
        proxy_set_header   Connection        $connection_upgrade;
        proxy_set_header   Host              $host;
        proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
        proxy_set_header   X-Forwarded-Host  $host;
    }
}
```

nginx refuses to load the 443 block until the certificate exists. On a
new host, start with the port-80 block alone, run
`certbot certonly --nginx -d mediakeeper.example.com`, then add the 443
block. certbot renews the certificate on its own: the redirect sits in
`location /` so certbot's challenge path still answers over HTTP.

### 2.3 Self-signed certificate for LAN-only use

If the instance never leaves a trusted LAN you can skip Let's Encrypt
and generate a self-signed pair:

```sh
openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
  -keyout mediakeeper.key -out mediakeeper.crt \
  -subj "/CN=mediakeeper.example.com"
```

Point the proxy at those files. Browsers will warn on first visit;
add the certificate to the device trust store to silence the warning.

---

## 3. MediaKeeper configuration

Three environment variables drive the proxy integration on MediaKeeper's
side. All are read at container startup.

| Variable | Default | Purpose |
|---|---|---|
| `TRUSTED_PROXIES` | empty | CSV of CIDR/IPs allowed to set `X-Forwarded-*`. When empty the headers are ignored entirely (failsafe). |
| `FRONTEND_ORIGIN` | empty | Public origin of the site, e.g. `https://mediakeeper.example.com`. Makes the chat WebSocket check strict; left empty behind a proxy, it triggers a startup warning. |
| `COOKIE_SECURE` | unset | Force `Secure` on session cookies regardless of detection. Set to `true` once TLS is in place. |

`TRUSTED_PROXIES` accepts bare IPs and CIDRs, comma-separated:

```env
TRUSTED_PROXIES=172.18.0.1
TRUSTED_PROXIES=172.18.0.1,<CDN_CIDR>
```

List the address each proxy connects from, never a whole LAN range.
Typical values:

- The Docker network gateway (Gateway field of
  `docker network inspect <project>_default`), e.g. `172.18.0.1`, for
  a proxy on the same host as the container: Docker relays its
  connections from that address, not from `127.0.0.1`. It can relay
  other connections to a published port from there too (IPv6 visitors,
  and every visitor on Synology), so publish the port on the loopback
  only (`127.0.0.1:8888:8888`). The gateway can change when the Compose
  network is recreated: pin it with a fixed subnet, as shown in
  [synology-dsm.md](../deployment/synology-dsm.md).
- The proxy container's own IP when it shares a network with
  MediaKeeper, pinned with `ipv4_address` (on a network created with a
  fixed subnet). Not the whole network: it contains the gateway.
  Visitors that Docker relays to the proxy container show up as the
  gateway: IPv6 ones unless the network has IPv6 enabled, and all of
  them on Synology. There, use DSM's reverse proxy
  ([synology-dsm.md](../deployment/synology-dsm.md)).

Set the three variables in the `environment:` section of MediaKeeper's
compose file:

```yaml
environment:
  - COOKIE_SECURE=true
  - FRONTEND_ORIGIN=https://mediakeeper.example.com
  - TRUSTED_PROXIES=172.18.0.1
```

Run `docker compose up -d` again
(`docker compose -f docker-compose.prod.yml up -d` for a quickstart
install): it recreates the container with the new values.

---

## 4. What MediaKeeper does with a trusted proxy

When the direct TCP client of an incoming request matches one of the
networks in `TRUSTED_PROXIES`:

- `X-Forwarded-For` is honoured: read from the right, the first IP that
  is not in `TRUSTED_PROXIES` becomes the request client IP, used by
  the audit log, the rate limiter and the security blocklist. Anything
  further left was written by the client and is ignored; a value that
  is not an IP stops the reading on the last valid address, a trusted
  proxy's.
- `X-Forwarded-Proto` is honoured: a value of `https` activates the
  `Secure` flag on session cookies and triggers the HSTS header.
- `X-Forwarded-Host` is honoured by the CSRF Origin/Referer check, so
  the browser-sent `Origin` is matched against the public hostname
  rather than the loopback hostname inside the container.

When the direct TCP client is **not** in the trusted set (or when the
list is empty) the headers are ignored regardless of their content.
This is the safe default for a container exposed directly on a LAN
without a proxy in front.

uvicorn's own `FORWARDED_ALLOW_IPS` and `UVICORN_FORWARDED_ALLOW_IPS`
variables are ignored: the container limits uvicorn's proxy trust to its
own loopback, so list your proxies in `TRUSTED_PROXIES`.

---

## 5. Validate the deployment

Once both sides are configured, verify the result with `curl`. Replace
the placeholder hostname with your own.

```sh
curl -i https://mediakeeper.example.com/api/health
```

Expected response headers (order may vary):

```
HTTP/2 200
content-type: application/json
content-security-policy: default-src 'self'; script-src 'self' https://www.youtube.com; ...
strict-transport-security: max-age=31536000; includeSubDomains
x-frame-options: DENY
x-content-type-options: nosniff
referrer-policy: strict-origin-when-cross-origin
permissions-policy: camera=(), microphone=(), geolocation=(), ...
```

Then verify the cookie flags by opening the login page and inspecting
the `Set-Cookie` header on `POST /api/auth/login`:

```
set-cookie: mk_token=...; HttpOnly; Secure; SameSite=lax; Path=/
set-cookie: mk_csrf=...;            Secure; SameSite=lax; Path=/
```

The presence of `Secure` proves that MediaKeeper detected the
`X-Forwarded-Proto: https` value through your trusted proxy.

---

## 6. Troubleshooting

**Boot log shows `COOKIE_HTTPS_FLAG=` instead of `COOKIE_SECURE=`.**
The boot log label `COOKIE_HTTPS_FLAG=` corresponds to the env var
`COOKIE_SECURE`. The log label avoids
the `SECURE` substring to keep static analysis (CodeQL) from
misclassifying the log line as a sensitive-data leak. You keep
configuring the env var under its own name (`COOKIE_SECURE=true`,
etc.) — only the log label differs.

**Cookies still emitted without `Secure` after configuring TLS.**
Check that `TRUSTED_PROXIES` lists the address the proxy connects
from. The container logs print one warning at startup
when no trust source is configured:
`COOKIE_SECURE is unset and TRUSTED_PROXIES is empty in
production-like mode`.
You can short-circuit detection by setting `COOKIE_SECURE=true` —
that override always wins.

**HTTP-only on a trusted LAN — silencing the warning.**
If you intentionally run MediaKeeper over plain HTTP on a LAN you
trust (no public exposure, no reverse proxy, no Internet route),
the startup warning above is informational and expected. Setting
`COOKIE_SECURE=false` acknowledges the trade-off
and silences the warning at every subsequent boot — the cookies
remain non-Secure, which is the only behaviour HTTP-only can
support. The **Security** tab of the settings keeps its own notice,
**Unencrypted access**, for as long as the page is opened over HTTP. Do **not** use this on any host reachable from outside
the LAN: an HTTP MITM there can replay session cookies.

**Browser blocks scripts/styles/images with a Content-Security-Policy
violation.**
The shipped policy allows `'self'` plus: the YouTube IFrame API for
scripts, inline styles and Google Fonts for styles, Google Fonts for
fonts, TMDB, Imgur and YouTube thumbnails for images (with `data:` and
`blob:`), and YouTube and Vimeo embeds for frames. If you deploy a
customisation that loads other origins, switch to
`MK_CSP_MODE=report-only` for a transition window and observe the
violations in the browser console. The policy is fixed in the image
(`CSP_DIRECTIVES` in `backend/core/security_headers.py`): add the
missing origins there and build your own image before going back to
enforce mode. A policy added at the proxy only restricts further.

**HSTS header is missing.**
HSTS is emitted only when MediaKeeper sees the request as HTTPS.
That requires either `request.url.scheme == "https"` (the proxy
forwards the connection over TLS to the container, rare) or the
`X-Forwarded-Proto: https` header coming from a trusted proxy.

**`X-Forwarded-Host` ignored / CSRF rejecting same-origin requests.**
The CSRF middleware computes the canonical origin from
`X-Forwarded-Host` only when the proxy is in `TRUSTED_PROXIES`. Add
the proxy's address to the list, then run `docker compose up -d` again
(with `-f docker-compose.prod.yml` for a quickstart install).

**Healthcheck failing after enabling TLS.**
The Docker healthcheck is `curl -f http://localhost:8888/api/health`,
issued from inside the container against `127.0.0.1`. That request
never traverses the proxy and never sees `X-Forwarded-*`, so it is
unaffected by `TRUSTED_PROXIES`. If it fails, the issue is unrelated
to TLS — inspect `docker logs mediakeeper`.

---

## 7. See also

- [`backup-restore.md`](backup-restore.md) — operator restore runbook.
- [`runbook-incidents.md`](runbook-incidents.md) — incident response
  procedures.
- [`monitoring.md`](monitoring.md) — runtime webhook alerts.
- [`web-app.md`](web-app.md) — the portal as an app, with notifications
  on phones: both need HTTPS.
