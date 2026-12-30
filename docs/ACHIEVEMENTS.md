# MediaKeeper Achievements — how to add a trophy

This document is the step-by-step guide for adding, removing or modifying a
trophy. It does not describe the existing implementation in detail (the code
is short and readable) — it exists so a contributor can extend the catalogue
**without** introducing drift between definitions, rules, triggers, i18n
and the frontend.

> Every change to the catalogue must pass the guardrails described below
> (pytest meta-tests + boot-time validation). If the integrity test turns
> red in CI, the catalogue is broken — fix it before pushing.

---

## 1. System overview

```
┌─────────────────────────┐    ┌────────────────────────────┐
│ achievement_defs_*.py   │    │  achievements_seed.py      │
│  (declarative, static)  │ ─► │  upsert + prune in DB      │
└──────────┬──────────────┘    └────────────┬───────────────┘
           │                                │
           ▼                                ▼
┌─────────────────────────┐    ┌────────────────────────────┐
│ trophy_rules/           │ ◄─►│ check_all_achievements     │
│  (one pure rule per     │    │ asks every rule, unlocks,  │
│  condition_type)        │    │ pays and announces         │
└─────────────────────────┘    └────────────┬───────────────┘
                                            │
                                            ▼
┌─────────────────────────┐    ┌────────────────────────────┐
│ Business service        │    │ safe_check_all_achievements│
│ (chat, lists, requests, │ ─► │ logged + silent wrapper    │
│  tickets, events, …)    │    │ source: "chat_message" …   │
└─────────────────────────┘    └────────────┬───────────────┘
                                            │
                                            ▼
                                ┌────────────────────────────┐
                                │ /api/portal/achievements/me│
                                │  → frontend trophy panel   │
                                └────────────────────────────┘
```

- **Definitions** (`achievement_defs_*.py`): pure data, no cross-imports with
  the rules. A trophy = a unique `id` + a `condition_type` + tiers.
- **Rules** (`trophy_rules/`): one pure function per `condition_type`. It
  takes a `Player`, everything known of one player, and answers a
  `Progress`, a value and the date of each step. It awaits nothing and
  writes nothing.
- **Loader** (`load_player`): reads what the rules asked for need, once per
  table, whatever their number.
- **Orchestrator** (`check_all_achievements`): loads the player once, asks
  every rule a trophy still depends on, and stores the answers. Apart from
  the debug tools, nothing else unlocks a trophy. A rule that raises is
  logged and the others are still asked. A failure that breaks the session
  (a failed write, for instance) makes the run raise: the wrapper rolls
  back, and only the trophies already given, each committed with its XP,
  are kept.
- **Wrapper** (`safe_check_all_achievements`): the single entry point for
  every business service. Logs `{user_id, source, duration_ms, unlocks}`
  per call. The variant `safe_check_all_achievements_in_new_session` is for
  `BackgroundTasks` that run outside of the HTTP session.

---

## 2. Add a standard trophy (tiered or standalone)

### 2.1 Define

Add one (or more) entries to `STANDARD_DEFS` in
`backend/services/portal/achievement_defs_standard.py`:

```python
{"id": "curator_1", "category": "community",
 "name_key": "portal.achievements.curator",
 "description_key": "portal.achievements.curator_desc",
 "icon": "Bookmark",
 "tier": 1, "xp_reward": 20, "threshold": 1,
 "condition_type": "lists_public_created",
 "next_tier_id": "curator_2",
 "secret": False, "sort_order": 300},
```

Conventions:

| Field            | Rule                                                     |
|------------------|----------------------------------------------------------|
| `id`             | English snake_case (`curator_1`, `librarian_3`).         |
| `name_key`       | `portal.achievements.<camelCase>` (one per family).      |
| `description_key`| `portal.achievements.<camelCase>_desc`.                  |
| `icon`           | Lucide name (`Bookmark`, `Library`, `Star`, …).          |
| `tier`           | 1 (Bronze) → 6 (Supreme). Tier 6 is reserved for "finale" families. |
| `xp_reward`      | Standard scale `20 / 50 / 110 / 220 / 500 / 1200`.       |
| `threshold`      | Strictly increasing along the chain (except whitelisted exception — `competitor`). |
| `condition_type` | A logical identifier shared by every tier of a family.   |
| `next_tier_id`   | The `id` of the next tier, or `None` for the last.       |
| `sort_order`     | Block of 10 per family (300, 310, …) to leave room.      |

### 2.2 Implement the `condition_type`

Pick the right module of `backend/services/portal/trophy_rules/` depending
on the domain:

| Module           | Domain                                                          |
|------------------|-----------------------------------------------------------------|
| `_viewing.py`    | Films, series and episodes watched, by title, by day or in a row. |
| `_series.py`     | Whole seasons, series and libraries, as the media server lists them. |
| `_titles.py`     | Year, language, genres, library and picture of a title.         |
| `_calendar.py`   | Anything that reads an hour, a day or a weekday.                |
| `_endurance.py`  | Time watched.                                                   |
| `_company.py`    | What the other players did.                                     |
| `_account.py`    | Leaderboard, profile, requests, tickets, chat, evenings, lists. |
| `_held.py`       | Trophies earned by holding others, the level, the masteries.    |

A rule that unlocks a trophy on the calendar never reads `started_at` in SQL: it follows
the time zone of the instance, which only the Python side knows. The finished months behind Competitor
are cut the same way, so changing the zone can reorder a past month.

A run of days in a row (the day streak, the gourmet) also skips the pause days, when the server
was down: `Player.paused_days`.

Saving a zone does not take back what the UTC clock gave. The full recalculation does. On an instance
that ran without one after it, the debug tools of the portal offer a fix: run the recheck of every trophy until nothing new comes,
simulate, then apply. Only the trophies of the hour unlocked before the zone was first saved are
judged, and a backup is made just before. The UTC clock is judged without pause days: there, they
could only take a trophy back. What the rule of the time gave on the saved clock stays: before you
make a rule of the hour ask for more, keep the one it replaces in `zone_correction/_former.py`.

Write the rule as a function that returns one moment per step, oldest
first. The value is their number, so it can never disagree with the dates:

```python
def classic(player: Player) -> Progress:
    return once(
        play.completed_at for play in player.finished
        if play.item_type == MOVIE and (title := player.title_of(play)) and title.production_year is not None
        and title.production_year < _CLASSIC_BEFORE
    )
```

- Watching means watching to the end: count `player.finished`, or
  `player.finished_on` by day, dated by `completed_at`. `player.plays` is for
  the few trophies about starting a title or giving it up.
- `once` serves a yes-or-no rule; `_progress.py` holds the other helpers.
- To count different titles, tell them apart with `player.apart(play)`: an
  episode watched here and imported as well is one. To find the same title
  again, compare `play.title_key`.
- To count different genres, ask `genres_of(play)`, which goes by the TMDB
  numbers: a media server can change its language, and take the genres of a
  series from another service. Never compare the words of a play.
- What nobody knows gives nothing. An imported play whose title has no known
  length may have reached the end, or not (`length_unknown`).
- A step whose date is not known for certain is `None`, never a close date:
  a recalculation would write it for good.
- A rule on what the libraries hold (`Need.INVENTORY`) answers `None` while
  nothing says it for certain: a library being filled, a media server that is
  off. The trophy is then neither given nor taken, and the progress shown
  stays. Two titles are one work when `_works.py` says so, and a play proves
  one when `_proofs.py` does: nowhere else.
- A series finished, or a season within a day, counts for good: the check that
  counts one keeps it (`finished_series.py`), by the plays that prove it. It
  still counts once the library lets go of it or gets one more season, under
  another name, TMDB id or season number, but no longer once one of these plays
  is erased or left out. Locking or resetting its trophy forgets it.
- A series that ended and left the library before any check counted it is
  told from the episodes TMDB lists (`emby_index/_outlines.py`), when its TMDB
  id is known, and not guessed from its name alone: all of them watched, and none beyond them played by anybody or
  last held by a library, which would then number them otherwise. Of one that
  goes on, only its seasons that ended two weeks ago are told so, never the
  whole of it. The full scan of the media server asks TMDB, with the questions
  the titles leave it. While a recalculation is awaited, a loop of its own asks
  about all of them, after every title somebody watched.
- A series that left before anything kept its TMDB id is looked for by its name
  in that loop (`named_series/`), once a recalculation is awaited and then to
  the end. The name is only where to look: the titles of the episodes played
  have to be those TMDB lists at the same places, three of them at least over
  the whole history and two thirds of those that compare, there and for each
  member, who needs one title of their own. Its plays then
  take an id of ours (`named_ids.py`), and the rules read them like any other.
  An episode played beyond the list is then one more of a series that is
  proved: only who saw it as well has finished it. Its imported episodes get
  a length: the one TMDB says, or a longer one when the media server said so of
  the file or, when it said nothing, when half of those who saw it to its end
  played that long. It goes with the id of ours once the series is back.
- For something counted outside of watching (`lists_public_created`,
  `requests_created`, …), add its query to `_counters.py`: the rule comes
  with it.
- Idempotency, the unlock and the XP grant belong to the orchestrator.

### 2.3 Register the rule

Add it to the `RULES` of its module, under its `condition_type`, with what
it needs loaded:

```python
"secret_classic": Rule(
    classic, frozenset({Need.PLAYS, Need.TITLES}), title_field="production_year", films_only=True,
),
```

`title_field` is what the rule reads of a title: no date is given after one
for which it is not known, an episode's series included unless the rule says
`films_only=True`. The titles the admin left out of the statistics reach no
rule. What else may have been lost since a play, whatever the rule, is
looked for in `_doubts.py`.

A rule that reads the clock of the instance (`play.local_start`,
`player.days`, `player.finished_on`, `player.watched_on`, `player.zone`) says
`by_the_clock=True`: once a time zone is chosen, `zone_correction` judges it
again on both clocks.

A rule that counts different things, like languages or genres, reads them from
`_THINGS` (`_titles.py`) and has a line in `KINDS` (`trophy_details.py`): its
player then sees which ones count, by unfolding the trophy. Never for a secret.

Then give it its place in `_ORDER` (`_registry.py`): trophies given by one
check are announced in that order. Without a rule, the meta-test
`test_every_condition_type_has_a_check_implementation` turns red.

Say also what a full recalculation may do of its trophies, in one line of
`full_recalc/_policy.py`: `TAKEN_BECAUSE` when the history can prove that one
was won by mistake, with the reason the screen gives, or `NEVER_TAKEN` when
the proof fades, like messages that get old, or when the rule used to count
something else. Without that line,
`test_every_rule_has_one_line_and_every_trophy_a_rule` turns red. A rule that
asks for more than it did takes trophies back there, and nowhere else.
The rules on measured time go in `ENDURANCE` as well: won before the time was
measured, their trophies go; won since, they stay for good. A Master, or the
Ultimate Collector, only goes when it misses a trophy its member had the day it
was won: adding one to a category takes none back.

Applying a recalculation (`full_recalc/_apply.py`) asks for the portal in
maintenance, a time zone, and a backup it makes itself. Everybody is written in
one transaction, by the very connection that holds the lock of
`recalc_lock.py`; nobody is told of anything, and what each member had is kept
in `full_recalc_undo`. It is done once: the next one only takes back the
trophies nothing could judge the first time, that the journal lists. For thirty
days, `_undo.py` gives everybody back what they had, but for what somebody
changed since. While a recalculation is awaited and the portal is closed, no
check gives anything: it would all come at once, on the day of today. For the
same reason, the recheck of everybody is refused as long as one is awaited.

One is awaited since the update (migration 107), or since the history of
another tool was imported (`recalc_awaited.py`). Those are two settings: what an
import proves is given, or dated anew when a check gave it since, and nothing is
taken back for it (`Past.imported_at`).

The administrator launches it from the debug page of the portal, tab
Maintenance. `_readiness.py` lists what one launched now would miss, `_job.py`
runs it behind the page. Each reason to take a trophy back or to leave it has
its sentence there, in both languages: `test_full_recalc_screen.py` turns red
without it. `scripts/rehearse_full_recalc.py` rehearses the whole of it on a
made-up installation: simulated, applied, undone.

A trophy that takes another player, to rank against, to watch with or to be
without, also goes in `NEEDS_SOMEBODY_ELSE` (`achievement_defs_constants.py`).
`achievements_required.py` leaves it out for a player the ranking shows nobody
else beside: the Masters, the Ultimate Collector and the percentage read that
one list, and would otherwise ask for what cannot be earned there. Out of reach
anywhere, or nearly, or earned only as often as the administrators allow, like
the answers to their polls, a trophy goes in `NEVER_REQUIRED`.

A trophy that takes something an installation can have nothing of, like a
series or TMDB, goes in `NEEDS_SOME_OF`. `trophies_lacking.py` notes once an
hour what there is none of, and in doubt leaves its last word: a title counts
as there after two weeks, and as gone once the readings of a week missed it.
Until it ever says so, everything is asked for. Whoever holds such a trophy
keeps it in their list. Then come the tiers of Collector above what is left.

### 2.4 Wire the trigger

Identify the service that mutates the data (create a list, send a message,
…) and call the wrapper **after the commit**:

- From an **API endpoint**: prefer `BackgroundTasks` to avoid slowing the
  response:

  ```python
  background_tasks.add_task(
      safe_check_all_achievements_in_new_session,
      user.id, "list_created",
  )
  ```

- From a **server-side service** (e.g. `lists.create_list`): direct call,
  the wrapper is silent by default:

  ```python
  await safe_check_all_achievements(db, user_id, source="list_created")
  ```

No duplication: one trigger per operation. If several trophies depend on
the same operation, the runner sweeps them all in a single call.

### 2.5 i18n FR + EN

In `frontend/src/locales/fr.json` **and** `frontend/src/locales/en.json`,
under `portal.achievements`:

```jsonc
"curator": "Curateur",
"curator_desc": "Listes publiques partagées avec la communauté",
```

(EN equivalent.) The meta-test
`test_every_definition_has_fr_and_en_translations` verifies that every
`name_key` / `description_key` resolves in both languages.

The catalogue of the administrator also says how each trophy is earned: one text
per rule, under `portal.admin.debug.howTo.<rule>`, in both languages. It tells
what the rule does today, limits included, in a sentence or two. Its numbers are
placeholders: `{threshold}` is the tier, any other one is read from the rule in
`trophy_how_to.py`. When a tier takes a single one, the text has two forms
(`one | several`). `test_trophy_how_to.py` turns red on a rule without a text, a
text without a rule and a number written by hand; a rule that changes its mind
without changing a number, only you can see.

### 2.6 pytest test

Ask the rule itself first, without a database: `_trophy_rule_helpers.py`
makes the plays and the player. A title only answers for the plays that bear
its name, or that last as long: an id alone proves nothing once the media
server was installed again.

```python
def test_an_old_film_is_a_classic():
    titles = {"item-1": Title(1950, "en", None, None, removed=False, name="Test Movie")}
    assert value_of("secret_classic", [a_play(NOON)], titles=titles) == 1
```

Then add one test that goes through the trigger, in
`backend/tests/test_achievements_account.py` or in a dedicated file:

```python
@pytest.mark.asyncio
async def test_first_public_list_unlocks_curator_bronze(db_session):
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    await lists_svc.create_list(
        db_session, user.id,
        {"name": "Best of 2025", "privacy": PRIVACY_PUBLIC_READONLY},
    )

    assert await ach_unlocked(db_session, user.id, "curator_1")
```

`backend/tests/data/trophy_reference.csv` pins what every trophy gives on
made-up histories. Add the line of a new trophy; for a rule changed on
purpose, the failure of `test_trophy_reference.py` prints the lines to
change, and no other line may move.

### 2.7 Portal changelog (FR + EN)

Under `[Unreleased] > Added` in `backend/CHANGELOG_PORTAL_FR.md` **and**
`backend/CHANGELOG_PORTAL_EN.md`, following the brevity rule (≤ 12 words,
user-facing language, no technical jargon).

---

## 3. Add a secret trophy

Same steps as §2, plus:

1. Define in `SECRET_DEFS` (not `STANDARD_DEFS`) with `secret: True`.
2. Add an entry to `SECRET_THEMES` (maps the `id` to a CSS theme name —
   `xmas`, `halloween`, etc.).
3. If the thematic category is not `secret`, fill in
   `SECONDARY_CATEGORIES` so the secret also shows up in the target
   category (special / dedication / watching / …).
4. Add the visual rendering in
   `frontend/src/components/portal/profile/TrophyFx.vue`: a thematic CSS
   block (particles, halo, …) for the new key. Without that block, the
   unlock will render as a generic glowing icon but without signature.
5. (Optional) If the secret unlocks a title, add it to `TITLE_REWARDS`.

The meta-test `test_every_secret_has_a_theme_mapping` enforces that no
secret is left without a CSS theme.

---

## 4. Modify an existing trophy

- **`threshold`** or **`xp_reward`**: transparent change at seed time.
  Users already unlocked stay unlocked (the seed never resets `unlocked`
  to `false`). New users must reach the new threshold.
- **`condition_type`**: avoid — invalidates existing progress. Prefer
  creating a new family.
- **`next_tier_id`**: change supported; the seed updates the chain in pass
  2 without touching individual progress.
- **`category`**: impacts the category's meta-master (each check works out how
  many trophies it asks that player for).

---

## 5. Remove a trophy

Delete the corresponding entry from `*_DEFS`. At the next boot:

1. `seed_achievements` (pass 3) deletes the `Achievement` row plus every
   associated `UserAchievement` (cascade `ON DELETE CASCADE`).
2. The frontend no longer sees the trophy in the `/me` payload.
3. Boot-time validation passes (the `id` no longer exists, so no orphan
   reference).

> The seed owns the catalogue: adding, changing or removing a trophy needs
> no Alembic migration. Any change to the database schema (a new table or
> column for a check) goes through an Alembic migration.

---

## 6. Conventions

| Aspect                     | Convention                                                |
|----------------------------|-----------------------------------------------------------|
| Slugs                      | English `snake_case` (`movie_buff_3`, `secret_christmas`).|
| i18n                       | `portal.achievements.<camelCase>` + `_desc` twin.         |
| Standard XP scale          | `20 / 50 / 110 / 220 / 500 / 1200`.                       |
| `sort_order`               | Block of 10 per family for headroom.                      |
| Max tier                   | 6 (Supreme) — reserved for "finale" families.              |
| Increasing thresholds      | Strict, except whitelist `_NON_MONOTONIC_FAMILIES`.       |
| Trigger source label       | Short, `snake_case` (`chat_message`, `list_created`).     |

---

## 7. Guardrails

| Mechanism                                                       | When                  | Effect                  |
|-----------------------------------------------------------------|-----------------------|-------------------------|
| `backend/tests/test_achievements_integrity.py`                  | CI / `pytest`         | Fail-loud on drift.     |
| `_validate_definitions()` in `achievements_seed.py`             | Dev / test boot       | Refuses to seed.        |
| `_validate_definitions()` in prod (`ENV=production`)            | Prod boot             | Log + continue.         |
| `backend/tests/test_trophy_reference.py`                        | CI / `pytest`         | Fails when a trophy changes on the pinned histories. |
| `backend/tests/test_trophy_how_to.py`                           | CI / `pytest`         | One "How to earn it" text per rule, FR + EN, with the numbers of the rule. |
| `_answer` in `achievements.py`                                  | Runtime               | A rule that raises is logged and does not stop the others. |
| `safe_check_all_achievements` (silent by default)               | Business triggers     | A runner regression does not break the origin endpoint. |

The meta-test covers:

- no duplicated `id` across the three `*_DEFS`;
- every declared `condition_type` has a rule, and every rule a trophy;
- every `next_tier_id` points to an existing `id`;
- strictly increasing thresholds per chain (except whitelist);
- every secret has its `SECRET_THEMES` entry;
- every meta targets a non-empty category;
- every `name_key` / `description_key` has FR + EN translations;
- `NEVER_REQUIRED`, `NEEDS_SOMEBODY_ELSE`, `NEEDS_SOME_OF` and
  `PLACEHOLDER_IDS` only reference existing `id`s.

If the suite passes and boot does not complain, the catalogue is
consistent.

---

## 8. Placeholders

A trophy can be declared before the data its rule needs is available. None is
today. They are listed in `PLACEHOLDER_IDS` (`achievement_defs_constants.py`).

Consequences:

- The runner **ignores** them (saves queries).
- `get_achievements_for_profile` **excludes** them from the `total_count`
  exposed to the frontend, so the global progress percentage reflects only
  what is actually reachable.
- The `Achievement` row stays in the DB to preserve any historical
  `UserAchievement` rows.

When a placeholder is implemented for real:

1. Remove its `id` from `PLACEHOLDER_IDS`.
2. Write and register its rule (2.2 and 2.3).
3. Update this document (this section).
4. The meta-test passes automatically (no specific change required for
   this `id`).

---

## 9. Antipatterns to avoid

- **Frontend-side trigger**: the frontend never decides that a trophy is
  won. The server keeps the ones still to announce and gives each to one
  page alone (`/api/portal/achievements/unlocks`); the regular check of
  the bell says how many wait, and `useTrophyWindow.js` shows them.
- **Internal EventBus**: considered then deferred. For ~10 trigger
  callsites, the indirection costs more than the benefits. Reassess
  post-v1.0 if the number of subscribers (Discord notifications per
  business event, dedicated audit log, …) exceeds 2.
- **Duplicating a `condition_type`** across two families: `night_watch`
  is shared between `all_nighter_*`, `secret_night_owl` and
  `secret_insomnia`. This is intentional — one signal, several scales. But
  do not multiply the pattern: when possible, distinguish via a new
  dedicated `condition_type`.
- **Modifying a seed already applied**: `seed_achievements` is
  re-entrant; you change the definitions, you re-run, that is all. No
  Alembic migration for catalogue data; only a schema change needs one.
