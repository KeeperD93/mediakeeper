# Contributing to MediaKeeper

<p align="center">
  <b>English</b> · <a href="CONTRIBUTING-fr.md">Français</a>
</p>

Thanks for considering a contribution. This file describes the **workflow** (dev setup, project structure, lint, tests, commits, PRs) and the **coding conventions** every contributor follows.

Before anything else, please read the [Code of Conduct](CODE_OF_CONDUCT.md) and the [Security policy](SECURITY.md).

---

## Prerequisites

- **Node.js** ≥ 22.22.2 or ≥ 24.15 and **npm** ≥ 10 (frontend)
- **Python** 3.14 (backend — only when running it locally, otherwise Docker is enough)
- **Docker** + **docker compose** (recommended for a production-like backend)
- **Git**

---

## Initial setup

```sh
git clone https://github.com/KeeperD93/mediakeeper.git
cd mediakeeper

# Frontend
cd frontend
npm install
cp .env.example .env
npm run dev            # http://localhost:5173

# In another terminal: the backend in Docker, from the root of the clone
docker compose up -d

# OR the backend locally, no Docker
cd backend
pip install -r requirements-dev.txt
export DATABASE_URL=sqlite+aiosqlite:///./dev.db
export JWT_SECRET_KEY=any-text-of-at-least-32-characters
uvicorn main:app --reload --port 8888
```

The interface looks for the backend on port 8888 (`API_TARGET` in `frontend/.env`). SQLite is enough to start; the application runs on PostgreSQL 16, which Docker brings along. The password of the `admin` account is shown once, in the logs or in the terminal.

Activate the commit hooks (Husky + commitlint):

```sh
cd <repo-root>
mkdir -p .husky
cp .husky-templates/pre-commit .husky/pre-commit
cp .husky-templates/commit-msg .husky/commit-msg
chmod +x .husky/*
git config core.hooksPath .husky
```

---

## Project structure

A short, high-level overview. The code itself is the source of truth.

```
mediakeeper/
├── backend/                   # FastAPI app
│   ├── main.py                # ASGI entrypoint, includes every router
│   ├── api/                   # HTTP routers (one folder/file per domain)
│   ├── services/              # business logic; routers stay thin and never touch the DB directly
│   ├── models/                # SQLAlchemy 2 models (one file per table, portal models under `portal/`)
│   ├── core/                  # cross-cutting: security, CSRF, encryption, pagination, logging, async helpers
│   ├── alembic/versions/      # DB migrations, applied at container boot
│   ├── CHANGELOG_FR.md        # admin user-facing changelog (FR source)
│   ├── CHANGELOG_EN.md        # admin user-facing changelog (EN mirror)
│   ├── CHANGELOG_PORTAL_FR.md # portal viewer changelog (FR source)
│   ├── CHANGELOG_PORTAL_EN.md # portal viewer changelog (EN mirror)
│   └── tests/                 # pytest suites
├── frontend/                  # Vue 3 SPA
│   └── src/
│       ├── components/        # presentational Vue SFCs (admin + portal/ namespace)
│       ├── composables/       # reusable logic + module-scope shared state (use*.js)
│       ├── views/             # router-level pages
│       ├── router/            # vue-router config
│       ├── locales/           # fr.json (source) + en.json (mirror)
│       ├── styles/            # design tokens + main stylesheet
│       ├── assets/styles/     # CSS files per domain
│       ├── constants/         # shared magic strings (status, slugs, event names)
│       └── utils/             # pure utilities
├── docs/                      # deployment and operations guides, how to add a trophy
├── .github/                   # CI workflows + Issue/PR templates + Dependabot config
├── .husky-templates/          # hooks to activate locally (pre-commit, commit-msg)
└── docker-compose.yml + Dockerfile + entrypoint.sh
```

The project is a **monolith on purpose**. Two surfaces (admin + portal) live in the same FastAPI app and the same Vue SPA, but use distinct JWT cookies (`mk_token` for admin, `rq_token` for portal) and distinct route trees.

| Layer    | Tech                                                                                               |
| -------- | -------------------------------------------------------------------------------------------------- |
| Frontend | Vue, Vue Router, vue-i18n, Vite, Chart.js, lucide-vue-next, Tiptap                                 |
| Backend  | FastAPI (Python), SQLAlchemy (async), Alembic, PyJWT, bcrypt, httpx, slowapi, cryptography, bleach |
| Database | PostgreSQL, embedded in the image; SQLite for most tests                                           |
| Quality  | ESLint, stylelint, Prettier, Vitest, Playwright, pytest, ruff, basedpyright, bandit, semgrep       |

---

## Coding conventions

These are the rules every PR must follow. They apply equally to features, fixes and refactors.

### Frontend

- **i18n** — every user-facing string goes through `$t('key')` / `t('key')`. Never hardcode French or English text in templates or scripts. Add the key to **both** `frontend/src/locales/fr.json` and `frontend/src/locales/en.json` (FR is the source, EN is the mirror). `npm run i18n:check`, also run by CI, fails when the code asks for a key that neither file holds.
- **Mobile-first** — default styles target the smallest viewport; widen via `@media (min-width: ...)`. Only use the project breakpoints from `frontend/src/styles/breakpoints.css`. Touch targets ≥ 44 × 44 px on mobile. `:hover` effects must be wrapped in `@media (hover: hover) { … }`.
- **Overflow safety** — page roots use `overflow-x: clip` (not `hidden`) so a wide descendant cannot trigger mobile auto-zoom-out and the document keeps scrolling vertically.
- **Design tokens** — never hardcode a colour, radius, font size, shadow or spacing if a token exists. Prefer the project token (e.g. `var(--accent-500)`, `var(--radius-btn)`) over a literal value.
- **No inline styles** — `style="..."` attributes are not allowed in templates except for genuinely runtime-computed values. Move presentational rules into a `<style scoped>` block or a CSS file under `assets/styles/`.
- **Four-layer pattern** — split work between:
  - **Component** (Vue SFC) — presentation, props, events, scoped style
  - **Composable** (`use*.js`) — reusable logic + shared state
  - **`useApi`** — the only HTTP boundary (handles CSRF, the language of the reader, 401 redirect). Never call `fetch()` directly from a component. `npm run api:check`, also run by CI, fails when an address or its method does not exist on the server; it needs the backend dependencies in the environment that `python` points to.
  - **Constants** (`frontend/src/constants/*.ts`) — every shared string (status, slug, event name)
- **Vue scoped CSS** — when extracting styles from a component into `assets/styles/...`, prefix every selector with the component's root class (e.g. `.pt-help-…`) to simulate scoping. Tokens-only values.
- **Icons** — single source `lucide-vue-next`; no inline `<svg>` or hand-drawn `<path>` for an icon already exposed by Lucide.

### Backend

- One router = one domain. Business logic lives in a service; a router never talks directly to the database.
- DB migration → a new Alembic file. Do **not** modify an existing migration once it has been applied.
- A request schema refuses the fields it does not know: `model_config = ConfigDict(extra="forbid")`. `backend/tests/test_request_schemas.py` fails on a new one without it; the older ones are listed there, and the list only shrinks.
- Errors surfaced to the user are **i18n codes** (e.g. `backup_failed`), not full sentences; the frontend translates them (`common.apiError` in the locales).
- Raise `HTTPException` for error paths. Do **not** return `200 OK + {"error": "..."}` from a router — it breaks observability and the frontend's `!res.ok` check.
- Use the `core/async_utils.safe_create_task` helper for fire-and-forget background tasks instead of raw `asyncio.create_task` — it logs unhandled exceptions instead of swallowing them.

- Adding or changing a trophy: follow [`docs/ACHIEVEMENTS.md`](docs/ACHIEVEMENTS.md).

### Cross-cutting

- **File size** — every applicative file (Vue, JS/TS, Python, CSS, tests included) targets **300 lines or less** as the soft limit. A file may legitimately reach **up to 400 lines** when it covers a tightly coupled widget or test scenario that cannot be split cleanly — flag the exception explicitly in the PR description. **500 lines is the hard ceiling**, checked by the commit hook and CI; migrations are the only exception. The files that were already longer are listed with their size in `file-size-baseline.json`: they may shrink, never grow. After splitting one, run `npm run sizes:check -- --update` from `frontend/` and commit the baseline.
- **Code language** — comments, docstrings, log messages, identifiers are written in English. The `fr.json` locale, the `CHANGELOG_*FR.md` files and the `-fr.md` documents are the only French-by-design surfaces.
- **Dates / timezones** — store UTC with timezone, transmit ISO 8601, format on the frontend with `Intl.DateTimeFormat` and the user locale. Never hardcode a timezone or `'fr-FR'`.

---

## Development workflow

### 1. Working branch

Fork the repository on GitHub, clone your fork, then create a branch:

```sh
git checkout -b feat/my-feature   # or fix/..., refactor/..., docs/..., chore/...
```

Recommended prefixes: `feat/`, `fix/`, `refactor/`, `docs/`, `chore/`, `perf/`.

### 2. Code

Use the shared frontend components (`MkSpinner`, `MkEmptyState`, `MkAvatar`, `MkConfirmDialog`) and utility classes (`mk-modal-sheet`, `pt-carousel-arrow`, `pt-edge-fade`) before introducing new ones. For backend services, follow the router-thin / service-thick split.

### 3. Lint and format

```sh
cd frontend
npm run lint              # ESLint
npm run stylelint         # stylelint
npm run format            # Prettier
npm run typecheck         # vue-tsc
```

For the backend, from the repository root:

```sh
pip install -r backend/requirements-dev.txt
python backend/scripts/ruff_baseline.py   # ruff, against the frozen issues
python backend/scripts/type_baseline.py   # types, against the frozen errors
bandit -r backend -ll -ii --exclude backend/tests   # security, nothing tolerated
```

Issues that predate these checks are counted in `ruff-baseline.json` and `type-baseline.json`, and tolerated; CI, and the commit hook for ruff, fail as soon as a file's count for a rule goes up. After fixing old issues, or moving or splitting a file, run the script with `--update` and commit the updated baseline. Type errors depend on the versions of the libraries: install the pinned ones first. To sort the imports of a file: `python -m ruff check --fix --select I <file>`.

The interface follows the same principle. `npm run stylelint` also applies the house rules of `frontend/scripts/stylelint-rules.mjs`: a `:hover` outside `@media (hover: hover)`, `transition: all`, a colour written outside the token sheets, a value copied behind a token (`var(--token, value)`), an invented breakpoint. What a file broke before a rule existed is counted, per file and per rule, in `frontend/stylelint-suppressions.json`. A file may have fewer problems than its count, never more: past it, stylelint lists them all, old and new, and `git diff` shows yours. `npm run lint` does the same for the templates, with `frontend/scripts/eslint-rules.mjs` and `frontend/eslint-suppressions.json`: a `role="dialog"` without `useFocusTrap()`, a `<select>` without the class `mk-select-chevron`.

- **After fixing some**, run `npm run lint:baseline` from `frontend/` and commit both files: it only lowers the counts, so the problems cannot come back. The commit hook asks for it.
- **After moving or splitting a file**, record the new paths with `npx stylelint <new files> --suppress` and `npx eslint <new files> --suppress-all`, then run `npm run lint:baseline`. The total must not go up.
- **On a merge conflict** in one of these files, keep the larger count, then run `npm run lint:baseline`.
- **A justified exception** is written where it stands: `/* stylelint-disable-next-line mediakeeper/<rule> -- reason */`, or `<!-- eslint-disable-next-line mediakeeper/<rule> -- reason -->` in a template.

Once Husky hooks are active (see _Initial setup_), `git commit` triggers `lint-staged` automatically on staged files. Committing Python files needs the development dependencies above, in the environment that `python` points to.

### 4. Tests

```sh
# Frontend unit tests
cd frontend
npm run test:unit               # single pass
npm run test:unit:watch         # watch mode
npm run test:coverage           # + coverage report

# End-to-end tests, the API being mocked (first: npx playwright install)
npm run test:e2e                # whole suite, on Chromium
npm run test:e2e:engines        # main journeys, on the engines of Safari and Firefox

# Backend tests (first: pip install -r backend/requirements-dev.txt)
cd backend
pytest                          # full suite
pytest -n auto                  # full suite, in parallel (much faster)
pytest tests/test_auth_login.py -v   # specific file
cd .. && pytest --cov           # + coverage, from the repository root
```

**Every new API endpoint must have at least one test.**

**The Docker image.** A pull request that touches the server, the dependencies or the image itself also builds it, for both architectures (`image.yml`). It is installed on an empty volume, then replaces the last published version, filled with made-up data: once normally, once cut in the middle of the migrations. Pages, sign-in, settings and every row must come through. To run the same checks, with Docker and next to your own installation, which they leave alone:

```sh
docker build --tag mediakeeper:test .
python3 .github/scripts/check-image.py install mediakeeper:test

git show v1.2.3:docker-compose.prod.yml > published.yml   # the last published version
python3 .github/scripts/check-image.py update mediakeeper:test ghcr.io/keeperd93/mediakeeper:v1.2.3 published.yml
```

The made-up data is in `backend/tests/_filled_database.py`: a new table needs a row there, or a test fails. The migrations alone are tried on it in a few seconds, on an empty PostgreSQL database named by `DATABASE_URL`: `python backend/scripts/check_migration_drift.py 068`, with the number of the last published migration. Every value of these rows must come through: a migration that changes one on purpose says so in `ON_PURPOSE`, below them, and one that renames or removes a column or a table in `MOVED`.

### 5. Commit

[Conventional Commits](https://www.conventionalcommits.org/) format:

```
<type>(<scope>): <subject>

[optional body]

[optional footer]
```

Allowed types: `feat`, `fix`, `refactor`, `perf`, `docs`, `style`, `test`, `build`, `ci`, `chore`, `revert`.

Examples:

```
feat(portal): add trophy unlock toast
fix(media-manager): handle empty filename in rename batch
refactor(stats): extract StatsUserPopover into composable
chore(deps): bump vite to 6.4.2
```

Header max length: 120 characters.

### 6. User-facing changelog

If the change is **visible to end users** (feature, UX fix, new option), add an `[Unreleased]` entry in the relevant changelog (admin or portal, FR + EN mirrored). Entries are short (≤ 12 words), describe the change in product terms, never name an external product or "inspiration source".

The project ships **two changelog pairs**:

- Admin / back-office: `backend/CHANGELOG_FR.md` ↔ `backend/CHANGELOG_EN.md` (versioned via `APP_VERSION`).
- Portal viewer: `backend/CHANGELOG_PORTAL_FR.md` ↔ `backend/CHANGELOG_PORTAL_EN.md` (versioned via `PORTAL_VERSION`).

A change touching both surfaces is logged in both pairs. **Do not add** an entry for: refactors, internal renames, technical migrations, tests, docs.

### 7. Pull request

```sh
git push origin feat/my-feature
# then open a PR on GitHub
```

In the PR description:

- **What it does** (1–2 sentences)
- **Why** (business context if applicable)
- **How to test** (reproducible steps)
- **Screenshots** if UI changes
- **Breaking changes** if any

Every PR must pass CI before review. A check that has nothing to do with your changes shows up as skipped.

### What CI checks

| Workflow            | What it runs, and how to run it yourself |
| ------------------- | ---------------------------------------- |
| `frontend.yml`      | From `frontend/`: `npm run i18n:check`, `npm run lint`, `npm run stylelint`, `npx prettier --check <your files>`, `npm run typecheck`, `npm run test:coverage`, `npm run build` |
| `frontend-e2e.yml`  | From `frontend/`: `npm run test:e2e`, `npm run test:e2e:engines` |
| `backend.yml`       | `python backend/scripts/ruff_baseline.py`, `python backend/scripts/type_baseline.py`, `pytest -n auto --cov`, the same tests on PostgreSQL, and the migrations (`backend/scripts/check_migration_drift.py`) |
| `repository.yml`    | From `frontend/`: `npm run sizes:check`, `npm run api:check` |
| `security.yml`      | `bandit` as above, `ruff check backend --isolated --select S --exclude backend/tests`, `pip-audit`, semgrep and, from `frontend/`, `npm audit --omit=dev --audit-level=high` |
| `image.yml`         | The checks of the Docker image, see _Tests_ |
| `commitlint.yml`, `pr-title.yml` | The commit messages and the title of the PR follow _Conventional Commits_ |
| `lint-extras.yml`   | `npx markdownlint-cli2` on the documents, and advice on the `Dockerfile` that blocks nothing |

---

## Adding a language (i18n)

The project currently ships **2 locales**: `fr.json` (source) and `en.json` (mirror). To add a new language:

1. Copy `frontend/src/locales/en.json` to `frontend/src/locales/<code>.json` (e.g. `de.json`, `es.json`).
2. Translate **all values** without touching the keys.
3. Register the code in `frontend/src/i18n.js` (loaded locales + native name shown in the picker).
4. From `frontend/`, run `npm run i18n:check` and make sure it reports no missing keys.
5. Open a PR titled `feat(i18n): add <language> locale`.

Translation contributions are welcome.

---

## Adding a dependency

**Frontend:**

```sh
cd frontend
npm install --save <pkg>        # runtime dependency
npm install --save-dev <pkg>    # dev dependency
```

**Backend:** pin its version in `backend/requirements.in`, or in `requirements-dev.in` for a tool or a test library. Then write the locked files again with [uv](https://docs.astral.sh/uv/); they hold every indirect dependency with its hash, and are never edited by hand:

```sh
cd backend
uv pip compile --universal --python-version 3.14 --generate-hashes --output-file requirements.txt requirements.in
uv pip compile --universal --python-version 3.14 --generate-hashes --output-file requirements-dev.txt requirements-dev.in
```

These commands keep the versions already locked. To move an indirect dependency, one with a known vulnerability for instance, add `--upgrade-package <name>` to both.

Rebuild the container, or `pip install -r requirements-dev.txt`.

Before adding any dependency:

1. Check that no native or already-installed solution covers the need.
2. Check the frontend bundle impact (`npm run build`) for frontend dependencies.
3. Check the licence is compatible (MIT / Apache 2 / BSD OK — GPL / AGPL needs justification, see [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)).
4. Check upstream health (recent releases, maintenance status, open issues).

---

## Working on the wiki

The project wiki lives in a **separate** repository (`mediakeeper.wiki.git`), cloned independently from this one. A fresh wiki clone does **not** inherit this repository's local git config, so your first commit there can be attributed to the wrong identity. Set your commit identity inside the wiki clone before committing:

```sh
git clone https://github.com/KeeperD93/mediakeeper.wiki.git
cd mediakeeper.wiki
git config user.name "<your name>"
git config user.email "<your email>"
```

---

## Release process

Releases are tagged from `main` via the CLI; the maintainer is the only person who triggers them. Contributors only need to know that their merged PRs accumulate in the `[Unreleased]` sections of the four changelogs (`backend/CHANGELOG_{EN,FR}.md`, `backend/CHANGELOG_PORTAL_{EN,FR}.md`) and will ship in the next tagged release.

### How a release is cut

1. A `chore(release): prepare vX.Y.Z` PR freezes the `[Unreleased]` sections into a dated `[X.Y.Z]` block in the four changelogs, and bumps the three version markers:
   - `APP_VERSION` in [`backend/api/changelog.py`](backend/api/changelog.py)
   - `PORTAL_VERSION` in [`backend/api/portal_changelog.py`](backend/api/portal_changelog.py)
   - `version` in [`frontend/package.json`](frontend/package.json)
2. The scan of its image stops that PR, then `main` until the tag: a tag never moves, so a version refused after it would lose its number. Once the PR is merged and the checks of `main` are green, the maintainer creates a signed `v*` tag locally and pushes only that tag (`git tag -s vX.Y.Z -m vX.Y.Z && git push origin vX.Y.Z`).
3. The [`.github/workflows/release.yml`](.github/workflows/release.yml) workflow builds an image for `linux/amd64` and one for `linux/arm64`, runs the checks of `image.yml` on both and scans them. It then publishes those very images to GHCR, without building them again, and creates the matching GitHub Release with a body extracted from the EN changelogs. Nothing goes online if a check fails, if a critical or high vulnerability has a fix, or if the scan could not run. After a fix to the workflow, it can be run by hand from `main` with the number of the version: it builds the tag, and refuses a version that is already published.
4. An image already online can be scanned again at any time, by hand (`image-scan.yml`). A vulnerability that now has a fix opens an alert under **Security → Code scanning**: rebuild with up-to-date base images, and release.

### Channels and GHCR tags

| Tag pushed                              | GHCR tags produced                                         |
| --------------------------------------- | ---------------------------------------------------------- |
| `vX.Y.Z` (stable)                       | `:vX.Y.Z` + `:X.Y` (floating minor) + `:latest`            |
| `vX.Y.Z-rc.N` / `-beta.N` (pre-release) | `:vX.Y.Z-…` + `:beta` (pre-release stays out of `:latest`) |

Only the latest stable line receives security back-ports (see [`SECURITY.md`](SECURITY.md)).

### Conventional commits

Commit subjects follow [Conventional Commits](https://www.conventionalcommits.org/) and are validated by `commitlint` in CI. Allowed types: `feat`, `fix`, `refactor`, `perf`, `docs`, `style`, `test`, `build`, `ci`, `chore`, `revert`.

End-user-visible changes also need an entry under the relevant `[Unreleased]` section, mirrored FR ↔ EN. Keep entries short (~12 words) and user-facing — implementation detail belongs in the commit body, not the changelog.

---

## Secrets

- **Never** commit secrets (API keys, passwords, tokens). Use environment variables.
- `.env` is gitignored. `.env.example` documents every variable the backend reads.
- If a secret leaks, revoke it **immediately** at the provider, then purge it from Git history.

---

## Updating this file

When a workflow convention changes (a new hook is activated, a test runner changes, a coding rule evolves…), update this file **in the same commit**. Stale docs help nobody.

---

## Questions

- **Bug reports & feature requests** — open a GitHub issue using the templates in `.github/ISSUE_TEMPLATE/`.
- **Discussions, help, ideas** — use [GitHub Discussions](https://github.com/KeeperD93/mediakeeper/discussions) or the project's Discord (link in the [README](README.md)).
- **Security disclosures** — see [`SECURITY.md`](SECURITY.md).
