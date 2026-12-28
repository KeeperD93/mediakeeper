# Third-party licences

MediaKeeper is distributed under the **GNU General Public License v3.0 or later** (see `LICENSE`).

This document lists the main third-party components shipped with or required by MediaKeeper, the licence each one is published under, and how they relate to the project. It is meant as a starting point for due-diligence reviews; for the authoritative licence text always consult the upstream project.

The list is built from `frontend/package.json`, `backend/requirements.in` and `backend/requirements-dev.in`. Transitive dependencies are not enumerated here — `npm ls` and `backend/requirements.txt` give the full tree.

> **Note on licence identifiers.** SPDX identifiers below are the most commonly published licences for each project; some packages are dual-licensed or have evolved over time. When in doubt, check the upstream `LICENSE` file in the installed version.

---

## Frontend runtime dependencies (`frontend/package.json` → `dependencies`)

| Package | SPDX licence | Notes |
|---|---|---|
| `vue` | MIT | Vue 3 framework. |
| `vue-router` | MIT | Routing. |
| `vue-i18n` | MIT | Internationalisation. |
| `chart.js` | MIT | Charting library used in stats views. |
| `grid-layout-plus` | MIT | Draggable grid layout. |
| `dompurify` | MPL-2.0 OR Apache-2.0 | HTML sanitiser for rich content rendered in the browser. Dual-licensed; see upstream `LICENSE`. |
| `lucide-vue-next` | ISC | Lucide icon set, Vue 3 bindings. The Lucide icons themselves are published under the ISC licence. |
| `@tiptap/core` and `@tiptap/extension-*`, `@tiptap/pm`, `@tiptap/starter-kit`, `@tiptap/vue-3` | MIT | Rich-text editor used in admin surfaces. |
| `@floating-ui/dom` | MIT | Positioning engine required by the rich-text editor. |

## Frontend dev / tooling dependencies (`frontend/package.json` → `devDependencies`)

| Package | SPDX licence | Notes |
|---|---|---|
| `vite` | MIT | Build tool. |
| `@vitejs/plugin-vue` | MIT | Vite plugin for Vue SFCs. |
| `@intlify/unplugin-vue-i18n` | MIT | Precompiles the locale files at build time. |
| `vitest` | MIT | Test runner. |
| `@vitest/coverage-v8` | MIT | Coverage reporter (V8). |
| `@vue/test-utils` | MIT | Vue testing utilities. |
| `vue-tsc` | MIT | Vue type checker. |
| `typescript` | Apache-2.0 | TypeScript compiler. |
| `eslint` and `@eslint/js`, `eslint-plugin-vue`, `eslint-config-prettier`, `eslint-plugin-prettier`, `typescript-eslint`, `vue-eslint-parser` | MIT | Linting toolchain. |
| `prettier` | MIT | Code formatter. |
| `stylelint` and `stylelint-config-recommended-vue`, `stylelint-config-standard` | MIT | Stylesheet linter and shared configs. |
| `postcss`, `postcss-html` | MIT | CSS post-processor and HTML adapter. |
| `tailwindcss` | MIT | Utility-first CSS framework (planned to be phased out in a post-1.0 frontend modernisation). |
| `@tailwindcss/postcss` | MIT | Tailwind CSS plugin for PostCSS. |
| `globals` | MIT | Globals reference data for ESLint. |
| `husky` | MIT | Git hooks runner. |
| `lint-staged` | MIT | Run linters on staged files. |
| `jsdom` | MIT | DOM implementation used by Vitest. |
| `lighthouse` | Apache-2.0 | Performance audits. |
| `@playwright/test`, `playwright` | Apache-2.0 | End-to-end test runner and browser automation. |
| `@axe-core/playwright` | MPL-2.0 | Accessibility testing engine, Playwright integration. |
| `autocannon` | MIT | HTTP benchmarking tool. |
| `@commitlint/cli`, `@commitlint/config-conventional` | MIT | Conventional Commits linter. |
| `@types/node` | MIT | Node.js type definitions. |
| `storybook` and `@storybook/addon-a11y`, `@storybook/addon-docs`, `@storybook/vue3-vite`, `eslint-plugin-storybook` | MIT | Component catalogue and its lint rules. |

## Backend runtime dependencies (`backend/requirements.in`)

| Package | SPDX licence | Notes |
|---|---|---|
| `fastapi` | MIT | Web framework. |
| `uvicorn[standard]` | BSD-3-Clause | ASGI server (the `[standard]` extras pull in additional libraries with their own licences). |
| `sqlalchemy` | MIT | ORM and SQL toolkit. |
| `asyncpg` | Apache-2.0 | Async PostgreSQL driver. |
| `pydantic` | MIT | Data validation and settings. |
| `httpx` | BSD-3-Clause | HTTP client. |
| `python-dotenv` | BSD-3-Clause | `.env` loader. |
| `psutil` | BSD-3-Clause | System metrics. |
| `bcrypt` | Apache-2.0 | Password hashing. |
| `PyJWT[crypto]` | MIT | JWT encoding / decoding. |
| `python-multipart` | Apache-2.0 | Multipart form parser. |
| `aiofiles` | Apache-2.0 | Async file I/O. |
| `alembic` | MIT | Database migration tool. |
| `slowapi` | MIT | Rate limiting for FastAPI. |
| `chardet` | LGPL-2.1-or-later | Character-encoding detector (subtitles). |
| `cryptography` | Apache-2.0 OR BSD-3-Clause | Cryptographic primitives (Fernet). Dual-licensed; see upstream `LICENSE`. |
| `bleach[css]` | Apache-2.0 | HTML sanitiser. |
| `cachetools` | MIT | In-memory caches with expiry. |

## Backend test dependencies (`backend/requirements-dev.in`)

Installed in CI and for local test runs only, never shipped in the Docker image.

| Package | SPDX licence | Notes |
|---|---|---|
| `pytest` | MIT | Test framework. |
| `pytest-asyncio` | Apache-2.0 | Async test support for pytest. |
| `pytest-cov` | MIT | Coverage plugin for pytest. |
| `pytest-randomly` | MIT | Randomises test order to surface hidden coupling. |
| `pytest-xdist` | MIT | Runs the test suite on several CPU cores. |
| `aiosqlite` | MIT | Async SQLite driver used by the test suite. |
| `ruff` | MIT | Python linter, run in CI and by the commit hook. |
| `bandit` | Apache-2.0 | Security linter for Python, run in CI. |
| `basedpyright` | MIT | Python type checker, run in CI. |
| `PyYAML` | MIT | Lets the test suite read the CI workflows. |
| `tzdata` | Apache-2.0 | Time zones for the systems that ship none, such as Windows. |

---

## External tools and runtimes

These are not Python or npm packages, but MediaKeeper relies on them at runtime or in containerised builds. This repository holds none of them. The published Docker image does hold Python, PostgreSQL 16, FFmpeg and the Debian packages they need, installed as they are from the `python` base image and from the Debian and PostgreSQL repositories. The licence of each package is in the image, in `/usr/share/doc/<package>/copyright`.

| Tool | Licence | How MediaKeeper uses it |
|---|---|---|
| **Python** | PSF License | Backend runtime, in the image. |
| **Node.js** | MIT (and bundled components) | Frontend build tooling. Used to build the image, absent from the result. |
| **PostgreSQL 16** | PostgreSQL Licence (BSD-style) | Database engine, in the image. |
| **FFmpeg** | GPL v2-or-later for the build of the image; LGPL v2.1-or-later or GPL v2-or-later elsewhere, depending on the build | Invoked as an external binary for media probing and processing. The image installs the Debian package, built with `--enable-gpl`. **Verify the licence of the specific FFmpeg build you ship before redistribution.** This repository does not vendor FFmpeg sources or binaries. |
| **Docker** images / `entrypoint.sh` / `Dockerfile` | Project-specific (GPL-3.0-or-later, see `LICENSE`) | The Dockerfile and helper scripts are part of MediaKeeper. The base images they `FROM` carry their own licences (see the corresponding upstream Docker Hub pages). |

## Data copied into the source

| Data | Licence | Notes |
|---|---|---|
| **Unicode** `confusables.txt` (UTS 39) | Unicode-3.0 | Letters drawn alike, reduced to those that read as Latin ones: `backend/services/portal/_display_name_lookalikes.py`. Copyright Unicode, Inc. |

## External services / APIs (data, not code)

MediaKeeper queries external APIs at runtime. These services are **not** distributed with the repository, but the data they return is governed by their respective terms.

| Service | Terms |
|---|---|
| **The Movie Database (TMDB) API** | TMDB API terms of use. MediaKeeper uses TMDB as a data source but is not endorsed or certified by TMDB. An attribution notice is shown on the **Credits** page of the portal. |
| **OpenSubtitles** | OpenSubtitles API terms of use. |
| **Discord webhooks** | Discord developer terms. |
| **Imgur** (when configured) | Imgur API terms. |
| **Emby** | Emby terms of service. Emby is a trademark of Emby LLC; MediaKeeper is not affiliated with or endorsed by Emby LLC. |
| **YouTube** and **Vimeo** | Terms of each service. Trailers are played in their own players, loaded by the browser. |
| **Google Fonts** | Google terms of service. The browser loads the Montserrat font (SIL Open Font License 1.1) from there. |

These services are integration points, not redistributed assets, and their licence does not propagate to MediaKeeper itself.

---

## How to verify the licence of an installed dependency

```sh
# Python
pip show <package> | findstr /I license
# or, to enumerate everything:
pip-licenses

# Node
npm ls --json <package>
# or, to enumerate everything:
npx license-checker --summary
```

If you spot a discrepancy between this document and the upstream licence — especially if a package has changed licence since this list was last reviewed — please open a pull request or contact the maintainers (see `SECURITY.md` for the contact channel).
