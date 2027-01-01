"""A series that left without its number is known by its name, then by the titles of its episodes: the plays of nobody else."""
from collections import defaultdict

import pytest

from services.portal.named_series import recognise
from tests._named_series_helpers import SEA, WOOD, FakeTmdb, Watched, as_group, watch
from tests._named_series_stories import STORIES

LANGUAGES = ("fr-FR", "en-US")


async def _linked(tmdb: FakeTmdb, watched: list[Watched], languages=LANGUAGES, known=(), with_series=()) -> dict[int, dict[str, tuple[str, ...]]]:
    """The titles linked to each series of TMDB, by member."""
    linked: dict[int, dict[str, tuple[str, ...]]] = {}
    for found in await recognise(tmdb.ask, as_group(watched, with_series), languages, known):
        theirs = defaultdict(tuple)
        for number in sorted(found.plays):
            theirs[watched[number].who] += (watched[number].title,)
        linked[found.tmdb_id] = dict(theirs)
    return linked


@pytest.fixture
def tmdb() -> FakeTmdb:
    return FakeTmdb()


@pytest.mark.parametrize("name", STORIES)
async def test_no_play_goes_to_a_series_it_is_not_of(name):
    story = STORIES[name]()
    languages = dict.fromkeys((f"{story.language}-{story.language.upper()}", *LANGUAGES))
    assert await _linked(story.tmdb, story.watched, list(languages)) == ({7: story.linked} if story.linked else {})


async def test_a_series_seen_under_its_name_is_found(tmdb):
    """Neither the case, nor the accents, nor what stands between the words matter."""
    tmdb.add(7, "Test Séries", SEA)
    tmdb.add(8, "Test Series: Miami", WOOD)
    assert await _linked(tmdb, watch("alice", SEA, name="test series")) == {7: {"alice": SEA}}


@pytest.mark.parametrize(("name", "titles"), [
    ("Testreihe", ("Der Hafen", "Der Leuchtturm", "Ebbe", "Der Sturm")), ("テスト物語", ("港の朝", "灯台", "引き潮", "嵐の夜")),
], ids=["de", "ja"])
@pytest.mark.parametrize("asked_first", [True, False])
async def test_the_name_and_the_titles_are_those_of_a_language(tmdb, name, titles, asked_first):
    language = {"Testreihe": "de-DE", "テスト物語": "ja-JP"}[name]
    tmdb.add(7, {language[:2]: name, "en": "Test Series"}, [{language[:2]: title, "en": f"The {title} tale"} for title in titles])
    languages = (language, *LANGUAGES) if asked_first else (*LANGUAGES, language)
    assert await _linked(tmdb, watch("alice", titles, name=name), languages) == {7: {"alice": titles}}


async def test_a_library_that_changed_its_language_is_read_in_both(tmdb):
    tmdb.add(7, "Test Series", [{"fr": french, "en": english} for french, english in zip(WOOD, SEA, strict=True)])
    seen = (*WOOD[:5], *SEA[5:])
    assert await _linked(tmdb, watch("alice", seen)) == {7: {"alice": seen}}


async def test_the_original_name_is_one_of_its_names(tmdb):
    tmdb.add(7, {"fr": "La Série", "en": "The Series"}, SEA, original_name="Test Series")
    assert await _linked(tmdb, watch("alice", SEA)) == {7: {"alice": SEA}}


@pytest.mark.parametrize("added", [" (2005)", " (US)", "(1999)"])
async def test_a_year_or_a_country_added_to_the_name_is_left_out(tmdb, added):
    tmdb.add(7, "Test Series", SEA)
    watched = watch("alice", SEA, name=f"Test Series{added}")
    assert await _linked(tmdb, watched) == {7: {"alice": SEA}}
    # Unless a series bears it: this one is not that one.
    tmdb.add(8, f"Test Series{added}", WOOD)
    assert await _linked(tmdb, watched) == {}


async def test_a_number_already_known_is_one_of_those_looked_at(tmdb):
    """Whatever name it bears now. It does not say that the name was never that of another."""
    tmdb.add(7, "Renamed since", SEA)
    assert await _linked(tmdb, watch("alice", SEA), known=[7]) == {7: {"alice": SEA}}
    tmdb.add(8, "Test Series", WOOD)
    assert await _linked(tmdb, [*watch("alice", WOOD), *watch("bob", SEA)], known=[7]) == {7: {"bob": SEA}, 8: {"alice": WOOD}}


async def test_a_version_of_another_country_already_known_is_not_taken_for_the_first(tmdb):
    """It bears four titles out of the six she saw."""
    tmdb.add(7, "Test Series", SEA[:8])
    tmdb.add(8, "Test Series", [*SEA[:4], *WOOD[4:6]])
    assert await _linked(tmdb, watch("alice", SEA[:6]), known=[8]) == {7: {"alice": SEA[:6]}}


async def test_a_name_made_of_signs_is_nobodys(tmdb):
    tmdb.add(7, "???", SEA)
    for name in ("!!!", "(2005)"):
        assert await _linked(tmdb, watch("alice", SEA, name=name)) == {}


async def test_the_plays_that_have_a_series_prove_it_for_the_others(tmdb):
    """They are left as they are. And those of a namesake it says nothing of are looked for."""
    tmdb.add(7, "Test Series", SEA)
    tmdb.add(8, "Test Series", WOOD)
    watched = watch("alice", SEA)
    assert await _linked(tmdb, watched, known=[7], with_series=range(2, 10)) == {7: {"alice": SEA[:2]}}
    assert await _linked(tmdb, [*watched, *watch("bob", WOOD)], known=[7], with_series=range(10)) == {8: {"bob": WOOD}}
    tmdb.asked.clear()
    assert await _linked(tmdb, watched, known=[7], with_series=range(10)) == {}
    assert tmdb.asked == []


@pytest.mark.parametrize(("namesakes", "found"), [(5, True), (6, False)])
async def test_a_name_too_many_series_bear_is_nobodys(tmdb, namesakes, found):
    tmdb.add(7, "Test Series", SEA)
    for number in range(100, 99 + namesakes):
        tmdb.add(number, "Test Series", WOOD)
    assert await _linked(tmdb, watch("alice", SEA)) == ({7: {"alice": SEA}} if found else {})


@pytest.mark.parametrize("titles", [SEA[:2], (*SEA[:2], "Episode 3", "Episode 4"), ("Episode 1", "Episode 2", "Episode 3")])
async def test_nothing_is_asked_of_a_series_that_cannot_be_proved(tmdb, titles):
    tmdb.add(7, "Test Series", SEA)
    specials = watch("alice", WOOD, season=0)
    unnumbered = [play._replace(place=(None, None)) for play in watch("alice", WOOD)]
    assert await _linked(tmdb, [*watch("alice", titles), *specials, *unnumbered]) == {}
    assert tmdb.asked == []


@pytest.mark.parametrize(("same", "found"), [(6, True), (5, False)])
async def test_two_titles_out_of_three_have_to_be_the_same(tmdb, same, found):
    """Some differ from one source to the other, here and there. With fewer, the version of another country would do."""
    tmdb.add(7, "Test Series", SEA[:9])
    others = (1, 4, 7, 5)[:9 - same]
    seen = tuple(WOOD[n] if n in others else title for n, title in enumerate(SEA[:9]))
    assert await _linked(tmdb, watch("alice", seen)) == ({7: {"alice": seen}} if found else {})


@pytest.mark.parametrize(("differ", "theirs"), [(1, 10), (2, 8)])
async def test_titles_that_all_differ_from_one_on_are_of_another_series(tmdb, differ, theirs):
    """One alone at the end proves nothing, no more than a whole season does. What says nothing of itself goes with them."""
    tmdb.add(7, "Test Series", SEA, WOOD)
    seen = (*SEA[:10 - differ], *WOOD[10 - differ:])
    assert await _linked(tmdb, watch("alice", seen)) == {7: {"alice": seen[:theirs]}}
    seen = (*SEA[:6], "Episode 7", *WOOD[7:7 + differ])
    assert await _linked(tmdb, watch("alice", seen)) == {7: {"alice": seen if differ == 1 else SEA[:6]}}


async def test_each_member_brings_two_titles_out_of_three(tmdb):
    tmdb.add(7, "Test Series", SEA)
    enough, too_few = (*SEA[:2], WOOD[2]), (SEA[0], *WOOD[1:3])
    watched = [*watch("bob", SEA), *watch("alice", enough), *watch("carol", too_few), *watch("dave", ["Episode 1", "Episode 2"])]
    assert await _linked(tmdb, watched) == {7: {"bob": SEA, "alice": enough}}


async def test_a_title_of_no_worth_is_nobodys_proof(tmdb):
    """« Auditions 5 » and « Эпизод 10 » say nothing next to those that only differ by their number, wherever these are: in the
    history of a member, or on TMDB alone."""
    untitled = {"en": "Эпизод 9"}, {"en": "Эпизод 10"}
    tmdb.add(7, "Test Series", [*SEA[:4], "Auditions 5", *SEA[5:8], *untitled])
    seen = (*SEA[:4], "Auditions 5", *SEA[5:8])
    watched = [*watch("bob", seen), *watch("alice", [f"Auditions {n}" for n in range(1, 9)]), *watch("carol", ["Эпизод 10"], first=10)]
    assert await _linked(tmdb, watched, ["en-US"]) == {7: {"bob": seen}}


async def test_what_no_title_tells_goes_with_the_rest(tmdb):
    """An episode TMDB does not list, one without a title, a special, and a season translated otherwise."""
    tmdb.add(7, "Test Series", SEA, [f"Ice {word}" for word in ("Road", "Bridge", "Palace")])
    seen = (*SEA[:9], "Episode 10", "The Epilogue")
    watched = [*watch("alice", seen), *watch("alice", WOOD[:3], season=2), *watch("alice", ["Making of"], season=0)]
    assert await _linked(tmdb, watched) == {7: {"alice": (*seen, *WOOD[:3], "Making of")}}


async def test_of_two_series_of_one_name_the_titles_tell_which(tmdb):
    """A version from another country bears half of them. All of them tell for one, and none for the other alone."""
    remake = (*SEA[:7], *WOOD[7:10])
    tmdb.add(8, "Test Series", remake)
    tmdb.add(7, "Test Series", SEA)
    assert await _linked(tmdb, watch("alice", SEA)) == {7: {"alice": SEA}}
    assert await _linked(tmdb, watch("alice", remake)) == {8: {"alice": remake}}
    # Each has titles for it: nobody can tell. Nor when neither knows the one that differs.
    assert await _linked(tmdb, watch("alice", (*SEA[:9], WOOD[9]))) == {}
    assert await _linked(tmdb, watch("alice", (*SEA[:7], WOOD[0]))) == {}


async def test_of_two_series_of_the_same_titles_the_order_tells_which(tmdb):
    tmdb.add(7, "Test Series", SEA)
    tmdb.add(8, "Test Series", [SEA[1], SEA[0], *SEA[2:]])
    assert await _linked(tmdb, watch("alice", SEA)) == {7: {"alice": SEA}}


async def test_titles_both_bear_say_nothing_against_the_right_one(tmdb):
    """Those that say nothing still go with the others."""
    tmdb.add(7, "Test Series", SEA)
    tmdb.add(8, "Test Series", [*SEA[:5], *WOOD[5:]])
    seen = (*SEA[:8], "Episode 9", "Episode 10")
    assert await _linked(tmdb, watch("alice", seen)) == {7: {"alice": seen}}


async def test_two_series_of_one_name_go_each_to_who_saw_it(tmdb):
    tmdb.add(7, "Test Series", SEA)
    tmdb.add(8, "Test Series", WOOD)
    assert await _linked(tmdb, [*watch("alice", SEA), *watch("bob", WOOD)]) == {7: {"alice": SEA}, 8: {"bob": WOOD}}
    both = [*watch("alice", [*SEA[:8], "Episode 9", "Episode 10"]), *watch("alice", WOOD[:7], days_ago=200)]
    assert await _linked(tmdb, both) == {7: {"alice": SEA[:8]}, 8: {"alice": WOOD[:7]}}


async def test_another_language_is_asked_for_the_seasons_in_doubt_alone(tmdb):
    """Every season played is asked about, even once the series is proved: the titles of another can say it is not this one."""
    tmdb.add(7, "Test Series", SEA, [{"fr": "Le Port", "en": title} for title in WOOD])
    await _linked(tmdb, [*watch("alice", SEA), *watch("alice", WOOD, season=2)])
    assert [question[:2] for question in tmdb.asked if "season" in question[0]] == [
        ("/tv/7/season/1", "fr-FR"), ("/tv/7/season/2", "fr-FR"), ("/tv/7/season/2", "en-US"),
    ]
