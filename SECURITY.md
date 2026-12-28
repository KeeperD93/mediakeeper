# Security policy

<p align="center">
  <b>English</b> · <a href="SECURITY-fr.md">Français</a>
</p>

## Reporting a vulnerability

**Please do not open a public issue for security problems.**

The preferred channel is **GitHub Private vulnerability reporting** (Security tab → "Report a vulnerability"). Reports stay private until coordinated disclosure.

If for any reason you cannot reach the Private vulnerability reporting form, open a brief, non-revealing public issue asking for a private channel and a maintainer will reply with one. **Do not include exploit details in that initial issue.**

When reporting, please include:

- A clear description of the issue
- The affected version (commit hash if possible)
- Steps to reproduce
- The expected impact and any proof of concept
- Whether you would like to be credited in the eventual advisory

---

## Supported versions

| Channel            | Image tag                                               | Supported                          |
| ------------------ | ------------------------------------------------------- | ---------------------------------- |
| Latest stable      | `:latest` (= the most recent `vX.Y.Z` without a hyphen) | ✅ Security fixes land here        |
| Pre-release        | `:beta` (= the most recent `vX.Y.Z-rc.N` / `-beta.N`)   | 🟡 Best-effort, no guarantees      |
| Older stable lines | any `:vA.B.Z` once a newer `vC.D.0` ships               | ❌ Please upgrade before reporting |

**Policy: latest stable only.** As a solo-maintainer project, MediaKeeper does not back-port security fixes to older minor lines. When a new stable release ships, only it (and the rolling `:latest` tag) receives further fixes.

While the project is still on the `v1.0.0-rc.x` line ahead of the first stable `v1.0.0`, the pre-release channel (`:beta`) is the most up-to-date code path and receives fixes first.

See [`docs/operations/updating.md`](docs/operations/updating.md) for how to update or switch between channels.

---

## What to expect

| Stage                                | Target                                    |
| ------------------------------------ | ----------------------------------------- |
| Acknowledgement of receipt           | within 72 hours                           |
| Initial triage / severity assessment | within 7 days                             |
| Fix or mitigation plan communicated  | within 30 days for confirmed issues       |
| Coordinated public disclosure        | after a fix ships, ideally within 90 days |

These targets are best-effort: this is a small project run by a maintainer in their spare time.

---

## Scope

**In scope:**

- Authentication and session management (admin login, Portal login, JWT handling)
- Authorisation and permissions (scope isolation, granular permissions)
- Server-side input validation and SQL/ORM safety
- Cryptography (Fernet-encrypted secrets in DB, password hashing, JWT signing)
- CSRF, XSS and other classic web vulnerabilities in the frontend or backend
- File handling (uploads, media path validation, Media Manager filesystem operations)
- Dependency vulnerabilities with a credible exploitation path on a default deployment

**Out of scope (unless you can demonstrate concrete impact):**

- Self-XSS requiring the victim to paste content into their own console
- Denial-of-service against a single self-hosted instance
- Best-practice findings without a reproducible exploit
- Issues in upstream third-party services — please report those upstream
- Vulnerabilities requiring physical access to the server

---

## Safe harbour

Good-faith security research is welcomed:

- Test only against your own deployment, never against another user's instance without their written consent
- Do not access, modify or destroy data that is not yours
- Do not run automated scans that generate denial-of-service load
- Stop and report as soon as you have enough evidence to write up the issue

We will not pursue legal action against researchers who follow this policy.

---

## Disclosure policy

We follow **coordinated disclosure**: we will work with the reporter to understand and reproduce the issue, keep the report confidential until a fix is released, and credit the reporter in the advisory unless they prefer to remain anonymous.

---

## Hardening notes

A few defensive choices already documented in the code base:

- Passwords are hashed with bcrypt (cost factor 12 by default).
- JWT secrets must be ≥ 32 bytes; the application refuses to start otherwise.
- Sensitive settings stored in the database (API keys, passwords, webhooks) are encrypted at rest with Fernet.
- CSRF protection uses a double-submit cookie pattern on every state-changing route.
- Login attempts are rate-limited and tracked in a dedicated table.
- A dedicated `Security` workflow runs `pip-audit`, `npm audit`, `bandit`, `ruff S` and `semgrep` on `main` after every merge, on the pull requests that touch the server or the dependencies, and every week. A pull request that fails one of them cannot be merged. `CodeQL` (Python, JavaScript and workflows) runs apart, on pull requests and every week.
- An image is only published once scanned: a critical or high vulnerability that has a fix stops the release.
- Server-side outbound HTTP (TMDB, OpenSubtitles, Discord webhooks, Imgur, the notifications sent to phones and browsers) routes through a DNS-pinned transport that resolves and validates the host inside the connect path: private/loopback/link-local addresses are refused, and the connect targets a validated IP literal so DNS rebinding cannot redirect the request between validation and TCP open. The original hostname is preserved for TLS SNI / certificate verification.
- The new-version check sends one anonymous request to the GitHub releases API at most every six hours, with no instance or user data; it can be turned off in **Settings → General** or with `MK_DISABLE_UPDATE_CHECK=true` (see [`docs/operations/updating.md`](docs/operations/updating.md#new-version-notice)).
- Transport confidentiality is **not** provided by the application: served over plain HTTP, sign-in credentials and the session cookie travel in the clear. Terminating TLS is the operator's part — see [`docs/operations/tls-deployment.md`](docs/operations/tls-deployment.md).
