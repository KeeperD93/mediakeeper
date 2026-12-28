# Contribuer à MediaKeeper

<p align="center">
  <a href="CONTRIBUTING.md">English</a> · <b>Français</b>
</p>

Merci de votre intérêt pour contribuer au projet. Ce fichier décrit le **workflow** (setup dev, structure du projet, lint, tests, commits, PRs) et les **conventions de codage** que chaque contributeur suit.

Avant toute chose, merci de lire le [Code de conduite](CODE_OF_CONDUCT-fr.md) et la [Politique de sécurité](SECURITY-fr.md).

---

## Prérequis

- **Node.js** ≥ 22.22.2 ou ≥ 24.15 et **npm** ≥ 10 (frontend)
- **Python** 3.14 (backend — uniquement si vous l'exécutez localement, sinon Docker suffit)
- **Docker** + **docker compose** (recommandé pour un backend en mode production-like)
- **Git**

---

## Configuration initiale

```sh
git clone https://github.com/KeeperD93/mediakeeper.git
cd mediakeeper

# Frontend
cd frontend
npm install
cp .env.example .env
npm run dev            # http://localhost:5173

# Dans un autre terminal : le backend dans Docker, depuis la racine du clone
docker compose up -d

# OU le backend en local, sans Docker
cd backend
pip install -r requirements-dev.txt
export DATABASE_URL=sqlite+aiosqlite:///./dev.db
export JWT_SECRET_KEY=un-texte-d-au-moins-32-caracteres
uvicorn main:app --reload --port 8888
```

L'interface cherche le backend sur le port 8888 (`API_TARGET` dans `frontend/.env`). SQLite suffit pour démarrer ; l'application tourne sur PostgreSQL 16, que Docker apporte. Le mot de passe du compte `admin` s'affiche une seule fois, dans les journaux ou dans le terminal.

Activez les hooks de commit (Husky + commitlint) :

```sh
cd <repo-root>
mkdir -p .husky
cp .husky-templates/pre-commit .husky/pre-commit
cp .husky-templates/commit-msg .husky/commit-msg
chmod +x .husky/*
git config core.hooksPath .husky
```

---

## Structure du projet

Vue d'ensemble courte et haut niveau. Le code lui-même fait foi.

```
mediakeeper/
├── backend/                   # Application FastAPI
│   ├── main.py                # Entrypoint ASGI, inclut chaque router
│   ├── api/                   # Routers HTTP (un dossier/fichier par domaine)
│   ├── services/              # Logique métier ; les routers restent fins et ne touchent jamais la DB directement
│   ├── models/                # Modèles SQLAlchemy 2 (un fichier par table, modèles portail sous `portal/`)
│   ├── core/                  # Transverse : sécurité, CSRF, chiffrement, pagination, logging, helpers async
│   ├── alembic/versions/      # Migrations DB, appliquées au boot du container
│   ├── CHANGELOG_FR.md        # Changelog admin user-facing (source FR)
│   ├── CHANGELOG_EN.md        # Changelog admin user-facing (miroir EN)
│   ├── CHANGELOG_PORTAL_FR.md # Changelog portail viewer (source FR)
│   ├── CHANGELOG_PORTAL_EN.md # Changelog portail viewer (miroir EN)
│   └── tests/                 # Suites pytest
├── frontend/                  # SPA Vue 3
│   └── src/
│       ├── components/        # Composants Vue présentationnels (admin + namespace portal/)
│       ├── composables/       # Logique réutilisable + état partagé module-scope (use*.js)
│       ├── views/             # Pages au niveau routeur
│       ├── router/            # Configuration vue-router
│       ├── locales/           # fr.json (source) + en.json (miroir)
│       ├── styles/            # Design tokens + main stylesheet
│       ├── assets/styles/     # Fichiers CSS par domaine
│       ├── constants/         # Magic strings partagés (statuts, slugs, noms d'événements)
│       └── utils/             # Utilitaires purs
├── docs/                      # Guides de déploiement et d'exploitation, ajouter un trophée
├── .github/                   # Workflows CI + templates Issue/PR + config Dependabot
├── .husky-templates/          # Hooks à activer localement (pre-commit, commit-msg)
└── docker-compose.yml + Dockerfile + entrypoint.sh
```

Le projet est un **monolithe assumé**. Deux surfaces (admin + portail) vivent dans la même app FastAPI et la même SPA Vue, mais utilisent des cookies JWT distincts (`mk_token` pour admin, `rq_token` pour portail) et des arbres de routes distincts.

| Couche          | Technique                                                                                          |
| --------------- | -------------------------------------------------------------------------------------------------- |
| Frontend        | Vue, Vue Router, vue-i18n, Vite, Chart.js, lucide-vue-next, Tiptap                                 |
| Backend         | FastAPI (Python), SQLAlchemy (async), Alembic, PyJWT, bcrypt, httpx, slowapi, cryptography, bleach |
| Base de données | PostgreSQL, embarqué dans l'image ; SQLite pour la plupart des tests                               |
| Qualité         | ESLint, stylelint, Prettier, Vitest, Playwright, pytest, ruff, basedpyright, bandit, semgrep       |

---

## Conventions de codage

Ces règles que chaque PR doit suivre. Elles s'appliquent aussi bien aux features, fixes et refactors.

### Frontend

- **i18n** — chaque chaîne user-facing passe par `$t('clé')` / `t('clé')`. Ne jamais hardcoder de texte français ou anglais dans les templates ou scripts. Ajoutez la clé **dans les deux** `frontend/src/locales/fr.json` et `frontend/src/locales/en.json` (FR est la source, EN est le miroir). `npm run i18n:check`, aussi lancé par la CI, échoue quand le code demande une clé absente des deux fichiers.
- **Mobile-first** — les styles par défaut ciblent le plus petit viewport ; élargir via `@media (min-width: ...)`. Utilisez uniquement les breakpoints du projet dans `frontend/src/styles/breakpoints.css`. Touch targets ≥ 44 × 44 px sur mobile. Les effets `:hover` doivent être wrappés dans `@media (hover: hover) { … }`.
- **Sûreté overflow** — les racines de page utilisent `overflow-x: clip` (pas `hidden`) pour qu'un descendant large ne déclenche pas l'auto-zoom-out mobile et que le document continue à scroller verticalement.
- **Design tokens** — ne jamais hardcoder une couleur, un radius, une font-size, une ombre ou un espacement si un token existe. Préférez le token du projet (par ex. `var(--accent-500)`, `var(--radius-btn)`) à une valeur littérale.
- **Pas de style inline** — les attributs `style="..."` ne sont pas autorisés dans les templates sauf pour les valeurs réellement calculées au runtime. Déplacez les règles présentationnelles dans un bloc `<style scoped>` ou un fichier CSS sous `assets/styles/`.
- **Pattern à quatre couches** — répartissez le travail entre :
  - **Composant** (Vue SFC) — présentation, props, events, style scoped
  - **Composable** (`use*.js`) — logique réutilisable + état partagé
  - **`useApi`** — l'unique frontière HTTP (gère le CSRF, la langue du lecteur, la redirection 401). Ne jamais appeler `fetch()` directement depuis un composant. `npm run api:check`, aussi lancé par la CI, échoue quand une adresse ou sa méthode n'existe pas sur le serveur ; il lui faut les dépendances du backend dans l'environnement vers lequel pointe `python`.
  - **Constantes** (`frontend/src/constants/*.ts`) — chaque chaîne partagée (statut, slug, nom d'événement)
- **Vue scoped CSS** — quand vous extrayez des styles d'un composant vers `assets/styles/...`, préfixez chaque sélecteur avec la classe racine du composant (par ex. `.pt-help-…`) pour simuler le scoping. Valeurs uniquement par tokens.
- **Icônes** — source unique `lucide-vue-next` ; pas de `<svg>` inline ni de `<path>` à la main pour une icône déjà exposée par Lucide.

### Backend

- Un router = un domaine. La logique métier vit dans un service ; un router ne parle jamais directement à la base de données.
- Migration DB → un nouveau fichier Alembic. **Ne pas** modifier une migration existante une fois qu'elle a été appliquée.
- Un schéma de requête refuse les champs qu'il ne connaît pas : `model_config = ConfigDict(extra="forbid")`. `backend/tests/test_request_schemas.py` échoue sur un nouveau schéma qui ne l'a pas ; les plus anciens y sont listés, et la liste ne fait que raccourcir.
- Les erreurs remontées à l'utilisateur sont des **codes i18n** (par ex. `backup_failed`), pas des phrases complètes ; le frontend les traduit (`common.apiError` dans les locales).
- Levez `HTTPException` pour les chemins d'erreur. **Ne pas** retourner `200 OK + {"error": "..."}` depuis un router — ça casse l'observabilité et la vérif `!res.ok` côté frontend.
- Utilisez le helper `core/async_utils.safe_create_task` pour les tâches d'arrière-plan fire-and-forget au lieu d'un `asyncio.create_task` brut — il logue les exceptions non gérées au lieu de les avaler.

- Ajouter ou modifier un trophée : suivez [`docs/ACHIEVEMENTS.md`](docs/ACHIEVEMENTS.md) (en anglais).

### Transverse

- **Taille des fichiers** — chaque fichier applicatif (Vue, JS/TS, Python, CSS, tests inclus) vise **300 lignes ou moins** comme limite souple. Un fichier peut légitimement atteindre **jusqu'à 400 lignes** quand il couvre un widget fortement couplé ou un scénario de test qui ne peut pas être splitté proprement — signalez l'exception explicitement dans la description de la PR. **500 lignes est le plafond dur**, vérifié par le hook de commit et la CI ; seules les migrations en sont exclues. Les fichiers qui étaient déjà plus longs sont listés avec leur taille dans `file-size-baseline.json` : ils peuvent raccourcir, jamais grossir. Après en avoir découpé un, lancez `npm run sizes:check -- --update` depuis `frontend/` et committez la base.
- **Langue du code** — les commentaires, docstrings, messages de log, identifiants sont écrits en anglais. La locale `fr.json`, les fichiers `CHANGELOG_*FR.md` et les documents `-fr.md` sont les seules surfaces françaises par design.
- **Dates / fuseaux horaires** — stockez en UTC avec timezone, transmettez en ISO 8601, formatez côté frontend avec `Intl.DateTimeFormat` et la locale utilisateur. Ne jamais hardcoder un fuseau horaire ou `'fr-FR'`.

---

## Workflow de développement

### 1. Branche de travail

Forkez le dépôt sur GitHub, clonez votre fork, puis créez une branche :

```sh
git checkout -b feat/ma-feature   # ou fix/..., refactor/..., docs/..., chore/...
```

Préfixes recommandés : `feat/`, `fix/`, `refactor/`, `docs/`, `chore/`, `perf/`.

### 2. Code

Utilisez les composants frontend partagés (`MkSpinner`, `MkEmptyState`, `MkAvatar`, `MkConfirmDialog`) et les classes utilitaires (`mk-modal-sheet`, `pt-carousel-arrow`, `pt-edge-fade`) avant d'en introduire de nouveaux. Pour les services backend, suivez le découpage router-fin / service-épais.

### 3. Lint et format

```sh
cd frontend
npm run lint              # ESLint
npm run stylelint         # stylelint
npm run format            # Prettier
npm run typecheck         # vue-tsc
```

Pour le backend, depuis la racine du dépôt :

```sh
pip install -r backend/requirements-dev.txt
python backend/scripts/ruff_baseline.py   # ruff, comparé aux remarques figées
python backend/scripts/type_baseline.py   # types, comparés aux erreurs figées
bandit -r backend -ll -ii --exclude backend/tests   # sécurité, rien n'est toléré
```

Les remarques antérieures à ces contrôles sont comptées dans `ruff-baseline.json` et `type-baseline.json`, et tolérées ; la CI, et le hook de commit pour ruff, échouent dès que le compte d'une règle augmente dans un fichier. Après avoir corrigé d'anciennes remarques, ou déplacé ou découpé un fichier, relancez le script avec `--update` et committez la base mise à jour. Les erreurs de types dépendent des versions des bibliothèques : installez d'abord celles qui sont figées. Pour trier les imports d'un fichier : `python -m ruff check --fix --select I <fichier>`.

L'interface suit le même principe. `npm run stylelint` applique aussi les règles maison de `frontend/scripts/stylelint-rules.mjs` : un `:hover` hors de `@media (hover: hover)`, `transition: all`, une couleur écrite hors des feuilles de tokens, une valeur recopiée derrière un token (`var(--token, valeur)`), un breakpoint inventé. Ce qu'un fichier enfreignait avant l'arrivée d'une règle est compté, par fichier et par règle, dans `frontend/stylelint-suppressions.json`. Un fichier peut avoir moins d'écarts que son compte, jamais plus : au-delà, stylelint les liste tous, anciens et nouveaux, et `git diff` montre les vôtres. `npm run lint` fait de même pour les templates, avec `frontend/scripts/eslint-rules.mjs` et `frontend/eslint-suppressions.json` : un `role="dialog"` sans `useFocusTrap()`, un `<select>` sans la classe `mk-select-chevron`.

- **Après en avoir corrigé**, lancez `npm run lint:baseline` depuis `frontend/` et committez les deux fichiers : la commande ne fait que baisser les comptes, pour que les écarts ne reviennent pas. Le hook de commit le demande.
- **Après avoir déplacé ou découpé un fichier**, enregistrez les nouveaux chemins avec `npx stylelint <nouveaux fichiers> --suppress` et `npx eslint <nouveaux fichiers> --suppress-all`, puis lancez `npm run lint:baseline`. Le total ne doit pas augmenter.
- **En cas de conflit de fusion** dans l'un de ces fichiers, gardez le plus grand des deux comptes, puis lancez `npm run lint:baseline`.
- **Une exception justifiée** s'écrit sur place : `/* stylelint-disable-next-line mediakeeper/<règle> -- raison */`, ou `<!-- eslint-disable-next-line mediakeeper/<règle> -- raison -->` dans un template.

Une fois les hooks Husky actifs (voir _Configuration initiale_), `git commit` déclenche automatiquement `lint-staged` sur les fichiers stagés. Committer des fichiers Python demande les dépendances de développement ci-dessus, dans l'environnement vers lequel pointe `python`.

### 4. Tests

```sh
# Tests unitaires frontend
cd frontend
npm run test:unit               # passe unique
npm run test:unit:watch         # mode watch
npm run test:coverage           # + rapport de couverture

# Tests de bout en bout, API simulée (avant : npx playwright install)
npm run test:e2e                # toute la suite, sur Chromium
npm run test:e2e:engines        # parcours principaux, sur les moteurs de Safari et de Firefox

# Tests backend (avant : pip install -r backend/requirements-dev.txt)
cd backend
pytest                          # suite complète
pytest -n auto                  # suite complète, en parallèle (bien plus rapide)
pytest tests/test_auth_login.py -v   # fichier spécifique
cd .. && pytest --cov           # + couverture, depuis la racine du dépôt
```

**Tout nouvel endpoint API doit avoir au moins un test.**

**L'image Docker.** Une PR qui touche le serveur, les dépendances ou l'image elle-même la construit aussi, pour les deux architectures (`image.yml`). Elle est installée sur un volume vide, puis remplace la dernière version publiée, remplie de données fictives : une fois normalement, une fois coupée au milieu des migrations. Pages, connexion, réglages et chaque ligne doivent s'y retrouver. Pour lancer les mêmes contrôles, avec Docker et à côté de votre propre installation, à laquelle ils ne touchent pas :

```sh
docker build --tag mediakeeper:test .
python3 .github/scripts/check-image.py install mediakeeper:test

git show v1.2.3:docker-compose.prod.yml > published.yml   # la dernière version publiée
python3 .github/scripts/check-image.py update mediakeeper:test ghcr.io/keeperd93/mediakeeper:v1.2.3 published.yml
```

Les données fictives sont dans `backend/tests/_filled_database.py` : une nouvelle table y demande une ligne, sinon un test échoue. Les migrations seules s'y essaient en quelques secondes, sur une base PostgreSQL vide désignée par `DATABASE_URL` : `python backend/scripts/check_migration_drift.py 068`, avec le numéro de la dernière migration publiée. Chaque valeur de ces lignes doit s'y retrouver : une migration qui en change une exprès le dit dans `ON_PURPOSE`, sous les données ; une qui renomme ou retire une colonne ou une table le dit dans `MOVED`.

### 5. Commit

Format [Conventional Commits](https://www.conventionalcommits.org/) :

```
<type>(<scope>): <sujet>

[corps optionnel]

[footer optionnel]
```

Types autorisés : `feat`, `fix`, `refactor`, `perf`, `docs`, `style`, `test`, `build`, `ci`, `chore`, `revert`.

Exemples :

```
feat(portal): add trophy unlock toast
fix(media-manager): handle empty filename in rename batch
refactor(stats): extract StatsUserPopover into composable
chore(deps): bump vite to 6.4.2
```

Longueur max du header : 120 caractères.

### 6. Changelog user-facing

Si le changement est **visible par l'utilisateur final** (feature, fix UX, nouvelle option), ajoutez une entrée `[Unreleased]` dans le changelog concerné (admin ou portail, FR + EN miroir). Les entrées sont courtes (≤ 12 mots), décrivent le changement en termes produit, ne nomment jamais un produit externe ni de « source d'inspiration ».

Le projet maintient **deux paires de changelogs** :

- Admin / back-office : `backend/CHANGELOG_FR.md` ↔ `backend/CHANGELOG_EN.md` (versionné via `APP_VERSION`).
- Portail viewer : `backend/CHANGELOG_PORTAL_FR.md` ↔ `backend/CHANGELOG_PORTAL_EN.md` (versionné via `PORTAL_VERSION`).

Un changement qui touche les deux surfaces est loggé dans les deux paires. **Ne pas ajouter** d'entrée pour : refactors, renommages internes, migrations techniques, tests, docs.

### 7. Pull request

```sh
git push origin feat/ma-feature
# puis ouvrir une PR sur GitHub
```

Dans la description de la PR :

- **Ce que ça fait** (1–2 phrases)
- **Pourquoi** (contexte métier si applicable)
- **Comment tester** (étapes reproductibles)
- **Captures d'écran** si changements UI
- **Breaking changes** s'il y en a

Chaque PR doit passer la CI avant relecture. Un contrôle sans rapport avec vos changements s'affiche comme ignoré.

### Ce que la CI vérifie

| Workflow            | Ce qu'il lance, et comment le lancer vous-même |
| ------------------- | ---------------------------------------------- |
| `frontend.yml`      | Depuis `frontend/` : `npm run i18n:check`, `npm run lint`, `npm run stylelint`, `npx prettier --check <vos fichiers>`, `npm run typecheck`, `npm run test:coverage`, `npm run build` |
| `frontend-e2e.yml`  | Depuis `frontend/` : `npm run test:e2e`, `npm run test:e2e:engines` |
| `backend.yml`       | `python backend/scripts/ruff_baseline.py`, `python backend/scripts/type_baseline.py`, `pytest -n auto --cov`, les mêmes tests sur PostgreSQL, et les migrations (`backend/scripts/check_migration_drift.py`) |
| `repository.yml`    | Depuis `frontend/` : `npm run sizes:check`, `npm run api:check` |
| `security.yml`      | `bandit` comme plus haut, `ruff check backend --isolated --select S --exclude backend/tests`, `pip-audit`, semgrep et, depuis `frontend/`, `npm audit --omit=dev --audit-level=high` |
| `image.yml`         | Les contrôles de l'image Docker, voir _Tests_ |
| `commitlint.yml`, `pr-title.yml` | Les messages de commit et le titre de la PR suivent _Conventional Commits_ |
| `lint-extras.yml`   | `npx markdownlint-cli2` sur les documents, et des conseils sur le `Dockerfile` qui ne bloquent rien |

---

## Ajouter une langue (i18n)

Le projet livre actuellement **2 locales** : `fr.json` (source) et `en.json` (miroir). Pour ajouter une nouvelle langue :

1. Copiez `frontend/src/locales/en.json` vers `frontend/src/locales/<code>.json` (par ex. `de.json`, `es.json`).
2. Traduisez **toutes les valeurs** sans toucher aux clés.
3. Enregistrez le code dans `frontend/src/i18n.js` (locales chargées + nom natif affiché dans le sélecteur).
4. Depuis `frontend/`, lancez `npm run i18n:check` et vérifiez qu'il ne signale aucune clé manquante.
5. Ouvrez une PR titrée `feat(i18n): add <langue> locale`.

Les contributions de traduction sont les bienvenues.

---

## Ajouter une dépendance

**Frontend :**

```sh
cd frontend
npm install --save <pkg>        # dépendance runtime
npm install --save-dev <pkg>    # dépendance dev
```

**Backend :** fixez sa version dans `backend/requirements.in`, ou dans `requirements-dev.in` pour un outil ou une bibliothèque de test. Réécrivez ensuite les fichiers verrouillés avec [uv](https://docs.astral.sh/uv/) ; ils contiennent chaque dépendance indirecte avec son empreinte et ne se modifient jamais à la main :

```sh
cd backend
uv pip compile --universal --python-version 3.14 --generate-hashes --output-file requirements.txt requirements.in
uv pip compile --universal --python-version 3.14 --generate-hashes --output-file requirements-dev.txt requirements-dev.in
```

Ces commandes gardent les versions déjà verrouillées. Pour faire monter une dépendance indirecte, par exemple une qui a une faille connue, ajoutez `--upgrade-package <nom>` aux deux.

Reconstruisez le conteneur, ou lancez `pip install -r requirements-dev.txt`.

Avant d'ajouter une dépendance :

1. Vérifiez qu'aucune solution native ou déjà installée ne couvre le besoin.
2. Vérifiez l'impact sur le bundle frontend (`npm run build`) pour les deps frontend.
3. Vérifiez la compatibilité de licence (MIT / Apache 2 / BSD OK — GPL / AGPL nécessite justification, voir [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md)).
4. Vérifiez la santé upstream (releases récentes, statut de maintenance, issues ouvertes).

---

## Travailler sur le wiki

Le wiki du projet vit dans un dépôt **séparé** (`mediakeeper.wiki.git`), cloné indépendamment de celui-ci. Un clone neuf du wiki **n'hérite pas** de la config git locale de ce dépôt : votre premier commit peut donc être attribué à la mauvaise identité. Réglez votre identité de commit dans le clone du wiki avant de committer :

```sh
git clone https://github.com/KeeperD93/mediakeeper.wiki.git
cd mediakeeper.wiki
git config user.name "<votre nom>"
git config user.email "<votre email>"
```

---

## Processus de release

Les releases sont taggées depuis `main` en CLI ; seul le mainteneur les déclenche. Les contributeurs ont juste à savoir que leurs PRs mergées s'accumulent dans les sections `[Unreleased]` des quatre changelogs (`backend/CHANGELOG_{EN,FR}.md`, `backend/CHANGELOG_PORTAL_{EN,FR}.md`) et seront livrées dans la prochaine release taggée.

### Comment une release est sortie

1. Une PR `chore(release): prepare vX.Y.Z` fige les sections `[Unreleased]` dans un bloc daté `[X.Y.Z]` dans les quatre changelogs, et bumpe les trois marqueurs de version :
   - `APP_VERSION` dans [`backend/api/changelog.py`](backend/api/changelog.py)
   - `PORTAL_VERSION` dans [`backend/api/portal_changelog.py`](backend/api/portal_changelog.py)
   - `version` dans [`frontend/package.json`](frontend/package.json)
2. L'analyse de l'image bloque cette PR, puis `main` jusqu'au tag : un tag ne bouge plus, une version refusée après lui perdrait son numéro. Une fois la PR mergée et les contrôles de `main` verts, le mainteneur crée un tag `v*` signé en local et pousse uniquement ce tag (`git tag -s vX.Y.Z -m vX.Y.Z && git push origin vX.Y.Z`).
3. Le workflow [`.github/workflows/release.yml`](.github/workflows/release.yml) construit une image pour `linux/amd64` et une pour `linux/arm64`, leur fait passer les contrôles de `image.yml` et les analyse. Il publie ensuite ces images-là sur GHCR, sans les reconstruire, et crée la GitHub Release correspondante avec un body extrait des changelogs EN. Rien n'est mis en ligne si un contrôle échoue, si une faille critique ou haute a un correctif, ou si l'analyse n'a pas pu se faire. Après une correction du workflow, il peut être lancé à la main depuis `main`, avec le numéro de la version : il construit le tag, et refuse une version déjà publiée.
4. Une image déjà en ligne peut être analysée de nouveau à tout moment, à la main (`image-scan.yml`). Une faille qui a désormais un correctif ouvre une alerte dans **Security → Code scanning** : reconstruire avec des images de base à jour, et publier.

### Canaux et tags GHCR

| Tag poussé                              | Tags GHCR produits                                             |
| --------------------------------------- | -------------------------------------------------------------- |
| `vX.Y.Z` (stable)                       | `:vX.Y.Z` + `:X.Y` (mineure flottante) + `:latest`             |
| `vX.Y.Z-rc.N` / `-beta.N` (pré-release) | `:vX.Y.Z-…` + `:beta` (la pré-release ne touche pas `:latest`) |

Seule la dernière ligne stable reçoit les correctifs de sécurité back-portés (voir [`SECURITY.md`](SECURITY.md)).

### Conventional commits

Les sujets de commit suivent [Conventional Commits](https://www.conventionalcommits.org/) et sont validés par `commitlint` en CI. Types autorisés : `feat`, `fix`, `refactor`, `perf`, `docs`, `style`, `test`, `build`, `ci`, `chore`, `revert`.

Les changements visibles côté utilisateur final nécessitent aussi une entrée dans la section `[Unreleased]` pertinente, en miroir FR ↔ EN. Gardez les entrées courtes (~12 mots) et orientées utilisateur — les détails d'implémentation vont dans le body du commit, pas le changelog.

---

## Secrets

- **Ne jamais** commiter de secrets (clés API, mots de passe, tokens). Utilisez des variables d'environnement.
- `.env` est gitignored. `.env.example` documente chaque variable lue par le backend.
- Si un secret fuite, révoquez-le **immédiatement** chez le fournisseur, puis purgez-le de l'historique Git.

---

## Mettre à jour ce fichier

Quand une convention de workflow change (nouveau hook activé, nouveau test runner, règle de codage qui évolue…), mettez à jour ce fichier **dans le même commit**. Une doc périmée n'aide personne.

---

## Questions

- **Rapports de bug & demandes de fonctionnalité** — ouvrir une issue GitHub via les templates dans `.github/ISSUE_TEMPLATE/`.
- **Aide, questions** — [Discord](https://discord.gg/A2hyNUUn6a) est le plus rapide. Les [GitHub Discussions](https://github.com/KeeperD93/mediakeeper/discussions) sont ouvertes aussi.
- **Signalements de sécurité** — voir [`SECURITY-fr.md`](SECURITY-fr.md).
