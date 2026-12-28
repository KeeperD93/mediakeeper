## Summary

<!-- 1–2 sentences: what this PR does. -->

## Why

<!-- Context / linked bug / ticket. Remove if self-explanatory. -->

## How to test

<!-- Reproducible steps to validate manually. -->

- [ ] Step 1
- [ ] Step 2

## Contributor checklist

See *Coding conventions* and *What CI checks* in `CONTRIBUTING.md` for the full list. Leave out the lines your change does not touch.

- [ ] Mobile-first responsive (project breakpoints, 44 px touch targets, hover-safe).
- [ ] Design tokens used everywhere they exist (no hardcoded colours, radii, font sizes).
- [ ] No `style="..."` inline in templates (unless genuinely runtime-computed).
- [ ] Components stay single-responsibility (presentation in SFC, logic in composables, HTTP only via `useApi`).
- [ ] User-facing strings go through i18n (`$t` / `t()`), FR + EN mirrored.
- [ ] User-facing changelog updated for visible changes (no third-party brand mentioned).
- [ ] File-size convention respected (≤ 300 lines per applicative file).
- [ ] Tests added or updated for critical endpoints / components.
- [ ] `npm run lint`, `npm run typecheck`, `npm run test:unit` pass locally.
- [ ] Server: `pytest` passes locally, and every new endpoint has a test.
- [ ] Server: a database change comes with a new Alembic migration; none already applied is edited.
- [ ] Server: errors shown to the user are i18n codes, not sentences.

## Breaking changes

<!-- If any: list + migration plan. Otherwise: "None". -->

## Screenshots (if UI)

<!-- Before / after. -->
