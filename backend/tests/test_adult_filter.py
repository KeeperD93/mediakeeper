"""Adult-content filtering for TMDB catalog responses."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services.portal.adult_filter import (
    ADULT_KEYWORD_IDS,
    ADULT_KEYWORDS_CSV,
    drop_adult,
    has_adult_keyword,
    has_adult_wording,
    is_adult_item,
)
from services.portal.discover_lists import _normalize

# Nothing confirmed by hand: only the automatic nets speak.
NO_MARKS = frozenset()


def test_drop_adult_removes_flagged_when_hiding():
    items = [{"tmdb_id": 1, "adult": False}, {"tmdb_id": 2, "adult": True}]
    assert drop_adult(items, hide_adult=True, marked=NO_MARKS) == [{"tmdb_id": 1, "adult": False}]


def test_drop_adult_keeps_everything_when_not_hiding():
    items = [{"tmdb_id": 1, "adult": False}, {"tmdb_id": 2, "adult": True}]
    assert drop_adult(items, hide_adult=True, marked=NO_MARKS) != items
    assert drop_adult(items, hide_adult=False, marked=NO_MARKS) == items


def test_drop_adult_handles_empty_and_none():
    assert drop_adult([], hide_adult=True, marked=NO_MARKS) == []
    assert drop_adult(None, hide_adult=True, marked=NO_MARKS) == []


def test_normalize_carries_adult_flag():
    assert _normalize({"id": 5, "title": "X", "adult": True})["adult"] is True
    # Absent flag normalises to False so existing TMDB rows stay visible.
    assert _normalize({"id": 6, "title": "Y"})["adult"] is False


def test_adult_keyword_set_is_precise():
    assert 198385 in ADULT_KEYWORD_IDS  # hentai
    assert 155477 in ADULT_KEYWORD_IDS  # softcore
    # Borderline-but-legit markers stay OUT to avoid hiding mainstream titles.
    assert 256466 not in ADULT_KEYWORD_IDS  # erotic (erotic thrillers)
    assert 195669 not in ADULT_KEYWORD_IDS  # ecchi (fan-service anime)
    assert 161919 not in ADULT_KEYWORD_IDS  # adult animation (South Park…)
    assert ADULT_KEYWORDS_CSV == ",".join(str(k) for k in ADULT_KEYWORD_IDS)


def test_allow_adult_requests_flag_registered_and_off_by_default():
    from services.portal.admin import PORTAL_SETTING_FLAGS
    assert PORTAL_SETTING_FLAGS.get("portal.allow_adult_requests") is False


def test_patch_schema_accepts_allow_adult_requests():
    from api.portal.admin import PortalSettingsUpdate
    assert PortalSettingsUpdate(allow_adult_requests=True).allow_adult_requests is True


def test_has_adult_keyword_detects_adult_ids():
    assert has_adult_keyword({198385}) is True          # hentai
    assert has_adult_keyword([155477, 18]) is True       # softcore + drama
    assert has_adult_keyword({18, 28}) is False          # drama + action only
    assert has_adult_keyword([]) is False
    assert has_adult_keyword(None) is False


@pytest.mark.asyncio
async def test_create_request_blocks_adult_when_disabled(db_session, monkeypatch):
    """A non-admin cannot request adult content while the admin policy is off."""
    from services.portal import requests_create

    async def _flag(db, key):
        # Adult requests stay off; the no-genre net stays on (its default).
        return key != "portal.allow_adult_requests"

    async def _signals(media_type, tmdb_id, db=None, *, strict=False):
        return {
            "adult": False, "title": "Test Movie", "overview": "",
            "genres": [18], "keyword_ids": {198385},  # hentai
        }

    monkeypatch.setattr("services.portal.admin.get_portal_flag", _flag)
    monkeypatch.setattr("services.tmdb.get_adult_signals", _signals)

    result = await requests_create.create_request(
        db_session, 1,
        {"tmdb_id": 999999, "media_type": "movie", "title": "X"},
        is_admin=False,
    )
    assert result == {"error": "adult_requests_disabled"}


class _BoomClient:
    """TMDB client stub whose every request raises — simulates an outage."""

    async def get(self, *args, **kwargs):
        raise RuntimeError("tmdb down")


class _StatusClient:
    """TMDB client stub returning a non-200 response — a TMDB-side error
    (rate limit, 5xx) that arrives as a real Response, not a transport
    exception, so it exercises the status_code branch of get_adult_signals."""

    def __init__(self, status_code):
        self._status_code = status_code

    async def get(self, *args, **kwargs):
        return SimpleNamespace(status_code=self._status_code, json=lambda: {})


@pytest.mark.asyncio
async def test_get_adult_signals_strict_raises_on_tmdb_error(monkeypatch):
    from services import tmdb

    async def _key(db=None):
        return "tmdb-key"

    monkeypatch.setattr("services.tmdb._get_tmdb_key", _key)
    monkeypatch.setattr("services.tmdb.get_external_client", lambda: _BoomClient())
    with pytest.raises(tmdb.TmdbUnavailable):
        await tmdb.get_adult_signals("movie", 1, None, strict=True)


@pytest.mark.asyncio
async def test_get_adult_signals_lenient_swallows_tmdb_error(monkeypatch):
    from services import tmdb

    async def _key(db=None):
        return "tmdb-key"

    monkeypatch.setattr("services.tmdb._get_tmdb_key", _key)
    monkeypatch.setattr("services.tmdb.get_external_client", lambda: _BoomClient())
    assert (await tmdb.get_adult_signals("movie", 1, None))["keyword_ids"] == frozenset()


@pytest.mark.asyncio
async def test_get_adult_signals_strict_raises_on_non_200(monkeypatch):
    # A non-200 TMDB response (503 here) is a genuine error distinct from a
    # transport failure: strict mode must raise so the adult-request guard
    # fails closed rather than treat an unverifiable item as clean.
    from services import tmdb

    async def _key(db=None):
        return "tmdb-key"

    monkeypatch.setattr("services.tmdb._get_tmdb_key", _key)
    monkeypatch.setattr("services.tmdb.get_external_client", lambda: _StatusClient(503))
    with pytest.raises(tmdb.TmdbUnavailable):
        await tmdb.get_adult_signals("movie", 1, None, strict=True)


@pytest.mark.asyncio
async def test_get_adult_signals_lenient_swallows_non_200(monkeypatch):
    from services import tmdb

    async def _key(db=None):
        return "tmdb-key"

    monkeypatch.setattr("services.tmdb._get_tmdb_key", _key)
    monkeypatch.setattr("services.tmdb.get_external_client", lambda: _StatusClient(503))
    assert (await tmdb.get_adult_signals("movie", 1, None))["keyword_ids"] == frozenset()


class _AnswersInTurn:
    """TMDB answering in turn: a status, or the overview it has. ``asked``: the language of each question."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    async def get(self, _url, params, **_kwargs):
        self.asked.append(params.get("language"))
        answer = self.answers.pop(0)
        status, overview = (200, answer) if isinstance(answer, str) else (answer, "A story.")
        return SimpleNamespace(
            status_code=status, headers={"Retry-After": "2"},
            json=lambda: {"adult": True, "overview": overview, "genres": [{"id": 18}]},
        )


async def _signals_of(monkeypatch, client, *, strict=True, **how):
    from services import tmdb

    async def _key(db=None):
        return "tmdb-key"

    monkeypatch.setattr(tmdb, "_get_tmdb_key", _key)
    monkeypatch.setattr(tmdb, "get_external_client", lambda: client)
    return await tmdb.get_adult_signals("movie", 1, None, strict=strict, **how)


@pytest.mark.asyncio
async def test_a_title_tmdb_does_not_have_is_told_from_an_outage(monkeypatch):
    from services.tmdb import TmdbUnavailable, TmdbUnknownTitle

    with pytest.raises(TmdbUnknownTitle):
        await _signals_of(monkeypatch, _AnswersInTurn(404))
    with pytest.raises(TmdbUnavailable) as outage:
        await _signals_of(monkeypatch, _AnswersInTurn(500))
    assert not isinstance(outage.value, TmdbUnknownTitle)


@pytest.mark.asyncio
async def test_too_many_questions_are_asked_again_once_by_whoever_can_wait(monkeypatch):
    from services import tmdb

    waited = AsyncMock()
    monkeypatch.setattr(tmdb.asyncio, "sleep", waited)
    client = _AnswersInTurn(429, 200)
    assert (await _signals_of(monkeypatch, client, patient=True, language="fr-FR"))["adult"] is True
    assert client.asked == ["fr-FR", "fr-FR"]
    waited.assert_awaited_once_with(2)  # as long as TMDB says

    for how, answers in (({}, (429, 200)), ({"patient": True}, (429, 429, 200))):
        with pytest.raises(tmdb.TmdbUnavailable):
            await _signals_of(monkeypatch, _AnswersInTurn(*answers), **how)


@pytest.mark.asyncio
async def test_a_summary_nobody_translated_is_read_in_english(monkeypatch):
    """TMDB leaves it empty, and the page of the title shows the English one: they must judge the same words."""
    client = _AnswersInTurn("", "A pornographic film.")
    assert (await _signals_of(monkeypatch, client, language="fr-FR"))["overview"] == "A pornographic film."
    assert client.asked == ["fr-FR", "en-US"]

    for language, overview in (("fr-FR", "Une histoire."), ("en-US", ""), (None, "")):
        client = _AnswersInTurn(overview)
        assert (await _signals_of(monkeypatch, client, language=language))["overview"] == overview
        assert client.asked == [language]


@pytest.mark.asyncio
async def test_a_summary_that_could_not_be_read_in_english_is_no_empty_one(monkeypatch):
    from services import tmdb

    with pytest.raises(tmdb.TmdbUnavailable):
        await _signals_of(monkeypatch, _AnswersInTurn("", 500), language="fr-FR")
    lenient = await _signals_of(monkeypatch, _AnswersInTurn("", 500), language="fr-FR", strict=False)
    assert "genres" not in lenient

    monkeypatch.setattr(tmdb.asyncio, "sleep", AsyncMock())
    client = _AnswersInTurn("", 429, "A pornographic film.")
    assert (await _signals_of(monkeypatch, client, language="fr-FR", patient=True))["overview"] == "A pornographic film."


@pytest.mark.asyncio
async def test_get_adult_signals_no_key_never_blocks(monkeypatch):
    # No TMDB key is a permanent config state, not an outage: the check is
    # inoperative and must never block, even in strict mode.
    from services import tmdb

    async def _no_key(db=None):
        return ""

    monkeypatch.setattr("services.tmdb._get_tmdb_key", _no_key)
    assert (await tmdb.get_adult_signals("movie", 1, None, strict=True))["keyword_ids"] == frozenset()


@pytest.mark.asyncio
async def test_create_request_fails_closed_when_adult_check_unavailable(db_session, monkeypatch):
    """A TMDB outage blocks the request instead of silently allowing it while
    the adult-requests policy is off."""
    from services.portal import requests_create
    from services.tmdb import TmdbUnavailable

    async def _flag(db, key):
        # Adult requests stay off; the no-genre net stays on (its default).
        return key != "portal.allow_adult_requests"

    async def _signals(media_type, tmdb_id, db=None, *, strict=False):
        raise TmdbUnavailable("tmdb_down")

    monkeypatch.setattr("services.portal.admin.get_portal_flag", _flag)
    monkeypatch.setattr("services.tmdb.get_adult_signals", _signals)

    result = await requests_create.create_request(
        db_session, 1,
        {"tmdb_id": 999999, "media_type": "movie", "title": "X"},
        is_admin=False,
    )
    assert result == {"error": "adult_check_unavailable"}


# --- Explicit-wording net -------------------------------------------------


def test_wording_catches_explicit_words_in_several_languages():
    assert has_adult_wording("Test Porn Movie") is True
    assert has_adult_wording("Test Porno 3") is True
    assert has_adult_wording(None, "Un collectif de pornographie belge") is True
    assert has_adult_wording("Test Hentai Movie") is True
    assert has_adult_wording("Test Pornografie") is True


def test_wording_ignores_substrings_and_borderline_words():
    # Word boundaries: a legit title must never be hidden by a substring.
    assert has_adult_wording("Popcorn Time") is False
    assert has_adult_wording("Pornography Test") is True  # control: the word itself
    # Words deliberately left out of the list, each a real false positive.
    assert has_adult_wording("Hardcore Test") is False
    assert has_adult_wording("Test Erotic Thriller") is False
    assert has_adult_wording("Sex Test Education") is False
    assert has_adult_wording("Test Adult Animation") is False


def test_wording_handles_blank_inputs():
    assert has_adult_wording() is False
    assert has_adult_wording(None, "", None) is False


# --- is_adult_item: the single decision point ------------------------------


def test_is_adult_item_flags_the_tmdb_boolean():
    assert is_adult_item({"adult": True, "title": "Test Movie", "genres": [18]}, marked=NO_MARKS) is True


def test_is_adult_item_flags_explicit_wording_in_title_or_overview():
    assert is_adult_item({"title": "Test Porn", "genres": [18]}, marked=NO_MARKS) is True
    assert is_adult_item(
        {"title": "Test Movie", "overview": "A porno shoot.", "genres": [18]}, marked=NO_MARKS,
    ) is True


def test_is_adult_item_flags_a_title_with_no_genre_at_all():
    assert is_adult_item({"title": "Test Movie", "genres": []}, marked=NO_MARKS) is True


def test_is_adult_item_keeps_a_genreless_title_when_the_net_is_off():
    assert is_adult_item(
        {"title": "Test Movie", "genres": []}, hide_genreless=False, marked=NO_MARKS,
    ) is False


def test_is_adult_item_stays_silent_when_the_source_carries_no_genres():
    # "genres" absent (another source) must not be read as "TMDB knows none":
    # that would empty a whole list.
    assert is_adult_item({"title": "Test Movie"}, marked=NO_MARKS) is False


def test_is_adult_item_keeps_a_normal_title():
    assert is_adult_item(
        {"adult": False, "title": "Test Movie", "overview": "A drama.", "genres": [18]}, marked=NO_MARKS,
    ) is False


# --- drop_adult: the nets reach every surface that calls it ---------------


def test_drop_adult_removes_untagged_pornographic_titles():
    items = [
        {"tmdb_id": 1, "title": "Test Movie", "genres": [18]},
        {"tmdb_id": 2, "title": "Test Porn", "genres": [18]},
        {"tmdb_id": 3, "title": "Test Movie 3", "overview": "Porno.", "genres": [18]},
        {"tmdb_id": 4, "title": "Test Movie 4", "genres": []},
    ]
    kept = drop_adult(items, hide_adult=True, marked=NO_MARKS)
    assert [i["tmdb_id"] for i in kept] == [1]


def test_drop_adult_keeps_genreless_titles_when_the_net_is_off():
    items = [
        {"tmdb_id": 1, "title": "Test Movie", "genres": []},
        {"tmdb_id": 2, "title": "Test Porn", "genres": [18]},
    ]
    kept = drop_adult(items, hide_adult=True, marked=NO_MARKS, hide_genreless=False)
    assert [i["tmdb_id"] for i in kept] == [1]


def test_drop_adult_still_keeps_everything_when_not_hiding():
    items = [{"tmdb_id": 1, "title": "Test Porn", "genres": []}]
    assert drop_adult(items, hide_adult=False, marked=NO_MARKS) == items


def test_normalized_item_feeds_the_nets():
    """The nets read the shape _normalize produces, not raw TMDB fields."""
    item = _normalize({
        "id": 7, "title": "Test Porn", "overview": "", "genre_ids": [18],
        "poster_path": "/p.jpg",
    })
    assert is_adult_item(item, marked=NO_MARKS) is True
    genreless = _normalize({"id": 8, "title": "Test Movie", "poster_path": "/p.jpg"})
    assert genreless["genres"] == []
    assert is_adult_item(genreless, marked=NO_MARKS) is True


def test_is_adult_item_reads_the_original_title():
    """TMDB localises title and overview; the original title does not move."""
    assert is_adult_item({
        "title": "Test Movie", "original_title": "Test Porno", "genres": [18],
    }, marked=NO_MARKS) is True


def test_adult_signals_shape_feeds_the_predicate():
    """get_adult_signals returns exactly what the nets read."""
    from services.tmdb import _EMPTY_ADULT_SIGNALS
    empty = _EMPTY_ADULT_SIGNALS
    assert set(empty) == {"adult", "title", "original_title", "overview", "keyword_ids"}
    # No genres key: a TMDB outage must not make the no-genre net fire.
    assert "genres" not in empty
    assert is_adult_item(dict(empty), marked=NO_MARKS) is False



# --- Admin switch for the "no genre at all" net ---------------------------


def test_hide_genreless_flag_registered_and_on_by_default():
    from services.portal.admin_settings import (
        HIDE_GENRELESS_SETTING,
        PORTAL_SETTING_FLAGS,
    )
    assert PORTAL_SETTING_FLAGS.get(HIDE_GENRELESS_SETTING) is True


def test_patch_schema_accepts_hide_genreless_titles():
    from api.portal.admin import _SETTING_OF_FIELD, PortalSettingsUpdate
    from services.portal.admin_settings import HIDE_GENRELESS_SETTING

    payload = PortalSettingsUpdate(hide_genreless_titles=False)
    assert payload.hide_genreless_titles is False
    assert _SETTING_OF_FIELD["hide_genreless_titles"] == HIDE_GENRELESS_SETTING


@pytest.mark.asyncio
async def test_turning_the_net_off_brings_genreless_titles_back(db_session):
    """End to end on the stored setting: write it, read it, and check the
    predicate follows."""
    from services.portal.admin_settings import (
        HIDE_GENRELESS_SETTING,
        get_portal_flag,
        update_portal_settings,
    )

    assert await get_portal_flag(db_session, HIDE_GENRELESS_SETTING) is True
    genreless = {"title": "Test Movie", "genres": []}
    assert is_adult_item(
        genreless,
        hide_genreless=await get_portal_flag(db_session, HIDE_GENRELESS_SETTING), marked=NO_MARKS,
    ) is True

    await update_portal_settings(db_session, {HIDE_GENRELESS_SETTING: False})

    assert await get_portal_flag(db_session, HIDE_GENRELESS_SETTING) is False
    assert is_adult_item(
        genreless,
        hide_genreless=await get_portal_flag(db_session, HIDE_GENRELESS_SETTING), marked=NO_MARKS,
    ) is False
