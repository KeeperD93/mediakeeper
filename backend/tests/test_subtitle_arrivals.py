"""The automatic download of subtitles looks at what arrives in the libraries, all of it, and at nothing else."""
from datetime import timedelta

import pytest

from models.subtitle_history import SubtitleDownload
from services import subtitle_arrivals
from services.settings import get_setting, set_setting
from tests._library_inventory_helpers import MediaServer, dealt_anew, episode, film
from tests._subtitle_arrivals_bench import Automatic

DAY = timedelta(days=1)
FOUND = {"results": [{"file_id": 7, "quality_score": 4.0, "language": "fr"}]}
SPENT = {"success": True, "remaining": 0}


@pytest.fixture
def server() -> MediaServer:
    return MediaServer(films=[film(1), film(2)], series=[episode(1), episode(2)])


@pytest.fixture
def automatic(db_session, monkeypatch, server) -> Automatic:
    return Automatic(db_session, monkeypatch, server)


async def test_what_arrives_is_looked_at_and_not_what_was_there(automatic, server):
    await automatic.settled()

    server.titles["films"].append(film(3))
    server.titles["series"].append(episode(3))
    await automatic.reads()

    assert sorted(await automatic.passes()) == ["Test Movie 3", "Test Series s1 3"]
    assert await automatic.passes() == []


async def test_a_library_that_is_still_being_read_brings_no_arrival(automatic, server):
    await automatic.settled()
    server.titles["films new"] = []
    for number in range(10, 14):  # The media server reads it hour after hour.
        server.titles["films new"].append(film(number))
        await automatic.reads()
        assert await automatic.passes() == []

    await automatic.reads()  # It brings nothing more.
    assert await automatic.passes() == []
    server.titles["films new"].append(film(14))
    await automatic.reads()

    assert await automatic.passes() == ["Test Movie 14"]


@pytest.mark.parametrize("libraries", ["the same", "others"])
async def test_a_media_server_installed_again_brings_no_arrival(automatic, server, libraries):
    await automatic.settled()
    films, episodes = dealt_anew(*server.titles["films"]), dealt_anew(*server.titles["series"])
    suffix = "" if libraries == "the same" else " again"
    server.titles = {f"films{suffix}": films[:1], f"series{suffix}": episodes[:1]}
    server.types = {f"films{suffix}": "movies", f"series{suffix}": "tvshows"}
    server.names = {f"films{suffix}": "films", f"series{suffix}": "series"}
    await automatic.reads()
    assert await automatic.passes() == []
    server.titles = {f"films{suffix}": films, f"series{suffix}": episodes}
    await automatic.reads(3)
    assert await automatic.passes() == []

    films.append(film(3))
    await automatic.reads()

    assert await automatic.passes() == ["Test Movie 3"]


async def test_a_film_renamed_in_the_media_server_is_no_arrival(automatic, server):
    await automatic.settled()

    server.titles["films"][0] = film(1, Name="Film d'essai 1")
    await automatic.reads()

    assert await automatic.passes() == []


async def test_a_film_renamed_the_day_it_comes_goes_on_being_looked_at_once_a_day(automatic, server):
    """Its file name first, its title once the media server has found it."""
    await automatic.settled()
    server.titles["films"].append(film(3))
    looks = await _a_day_later(automatic)
    server.titles["films"][-1] = film(3, Name="Film d'essai 3")

    for _ in range(3):
        looks += await _a_day_later(automatic)

    assert looks == ["Test Movie 3", *["Film d'essai 3"] * 3]


async def test_an_id_dealt_to_another_title_does_not_make_it_an_arrival(automatic, server):
    await automatic.settled()
    server.titles["films"].append(film(3))
    assert await _a_day_later(automatic) == ["Test Movie 3"]

    server.titles["films"].pop()
    server.titles["series"][0] = episode(1, Id="f3")

    assert await _a_day_later(automatic) == []


async def _a_day_later(automatic) -> list[str]:
    await automatic.reads()
    looks = await automatic.passes()
    automatic.at += DAY
    return looks


async def test_a_better_copy_of_a_film_is_an_arrival(automatic, server):
    await automatic.settled()

    server.titles["films"][0] = film(1, Id="better", RunTimeTicks=60_070_000_001)
    await automatic.reads()

    assert await automatic.passes() == ["Test Movie 1"]


async def test_more_than_a_pass_takes_are_all_looked_at(automatic, server, monkeypatch):
    monkeypatch.setattr(subtitle_arrivals, "AT_ONCE", 3)
    await automatic.settled()
    server.titles["films"] += [film(number) for number in range(10, 14)]
    server.titles["series"] += [episode(number) for number in range(10, 14)]
    await automatic.reads()

    passes = [await automatic.passes() for _ in range(4)]

    assert [len(one) for one in passes] == [3, 3, 2, 0]
    assert len({title for one in passes for title in one}) == 8


async def test_a_title_without_subtitle_is_looked_at_once_a_day_for_a_week(automatic, server):
    await automatic.settled()
    server.titles["films"].append(film(3))
    came = automatic.at

    looks = []
    for _ in range(12 * 4):
        await automatic.reads(every=timedelta(hours=6))
        looks += [(automatic.at - came - timedelta(hours=6)) / DAY for _title in await automatic.passes()]

    assert looks == [0, 1, 2, 3, 4, 5, 6, 7]


async def test_a_title_is_left_once_its_subtitle_is_there(automatic, server):
    await automatic.settled()
    server.titles["films"].append(film(3))
    await automatic.reads()
    assert await automatic.passes() == ["Test Movie 3"]

    automatic.streams["Test Movie 3"] = [{"Type": "Subtitle", "Codec": "subrip", "Language": "fra"}]
    automatic.at += DAY
    await automatic.reads()

    assert await automatic.passes() == []


async def test_a_stop_of_several_days_is_made_up_for_in_one_look(automatic, server):
    await automatic.settled()
    server.titles["films"].append(film(3))
    await automatic.reads()

    automatic.at += 5 * DAY
    await automatic.reads()

    assert await automatic.passes() == ["Test Movie 3"]
    assert await automatic.passes() == []


async def test_the_quota_once_spent_stops_everything_for_an_hour(automatic, server):
    automatic.finds.return_value = FOUND
    await automatic.settled()
    server.titles["films"] += [film(number) for number in range(3, 7)]
    await automatic.reads()

    automatic.gives.return_value = SPENT
    assert await automatic.passes() == ["Test Movie 3"]
    for minutes in (5, 55):
        assert await automatic.passes(automatic.at + timedelta(minutes=minutes)) == []

    # Still spent: the one that is refused is the first to be looked at the next time.
    automatic.gives.return_value = {"error": "quota_exhausted"}
    assert await automatic.passes(automatic.at + timedelta(minutes=61)) == ["Test Movie 4"]
    automatic.gives.return_value = {"success": True, "remaining": 9}
    assert await automatic.passes(automatic.at + timedelta(minutes=122)) == ["Test Movie 4", "Test Movie 5", "Test Movie 6"]


async def test_a_failure_stops_for_an_hour_and_holds_nobody_back(automatic, server):
    await automatic.settled()
    server.titles["films"] += [film(3), film(4)]
    await automatic.reads()

    automatic.finds.return_value = {"error": "search_failed", "results": []}
    assert await automatic.passes() == ["Test Movie 3"]
    assert await automatic.passes(automatic.at + timedelta(minutes=5)) == []
    automatic.finds.return_value = {"results": []}
    assert await automatic.passes(automatic.at + timedelta(minutes=61)) == ["Test Movie 4"]

    automatic.at += DAY
    await automatic.reads()
    assert await automatic.passes() == ["Test Movie 3", "Test Movie 4"]


async def test_what_goes_wrong_here_stops_nothing_for_good(automatic, server):
    await automatic.settled()
    server.titles["films"] += [film(3), film(4)]
    await automatic.reads()

    automatic.finds.side_effect = RuntimeError
    assert await automatic.passes() == ["Test Movie 3"]
    automatic.finds.side_effect = None

    assert await automatic.passes(automatic.at + timedelta(minutes=61)) == ["Test Movie 4"]


@pytest.mark.parametrize("error", ["subtitle_exists", "path_outside_configured_zones", "folder_not_writable"])
async def test_a_refusal_about_one_title_does_not_stop_the_others(automatic, server, error):
    automatic.finds.return_value = FOUND
    automatic.gives.return_value = {"error": error}
    await automatic.settled()
    server.titles["films"] += [film(3), film(4)]
    await automatic.reads()

    assert await automatic.passes() == ["Test Movie 3", "Test Movie 4"]


async def test_a_file_not_opened_yet_waits_for_the_next_day(automatic, server):
    """It may hold the subtitles. A link to a video never says: it is looked at all the same."""
    await automatic.settled()
    server.titles["films"].append(film(3))
    automatic.streams["Test Movie 3"] = []
    await automatic.reads()
    assert await automatic.passes() == []

    automatic.at += DAY
    await automatic.reads()

    assert await automatic.passes() == ["Test Movie 3"]


async def test_a_media_server_that_does_not_answer_is_asked_again(automatic, server):
    await automatic.settled()
    server.titles["films"].append(film(3))
    await automatic.reads()

    automatic.answers = False
    assert await automatic.passes() == []
    automatic.answers = True

    assert await automatic.passes() == ["Test Movie 3"]


async def test_a_title_gone_since_is_passed_over(automatic, server):
    await automatic.settled()
    server.titles["films"] += [film(3), film(4)]
    await automatic.reads()
    server.titles["films"].remove(film(3))

    assert await automatic.passes() == ["Test Movie 4"]


@pytest.mark.parametrize("gone", [["films"], ["films", "series"]])
async def test_a_disk_that_comes_back_brings_no_arrival(automatic, server, monkeypatch, gone):
    monkeypatch.setattr("services.stats_aggregator.libraries._inventory.SETTLED_READINGS", 3)
    await automatic.settled()
    held = dict(server.titles)
    server.titles |= dict.fromkeys(gone, [])
    await automatic.reads(5)
    assert await automatic.passes() == []

    server.titles |= held
    await automatic.reads()

    assert await automatic.passes() == []


@pytest.mark.parametrize("kept", [
    "2026-05-01T00:00:00+00:00", "", "[]", '{"libraries": {"1": 2}, "lines": [], "waits_until": null}',
])
async def test_an_update_starts_from_what_the_libraries_hold(automatic, server, db_session, kept):
    await set_setting(db_session, "subtitle_auto.last_check", kept)
    await automatic.settled()
    server.titles["films"].append(film(3))
    await automatic.reads()

    assert await automatic.passes() == ["Test Movie 3"]


async def test_nothing_is_kept_or_asked_without_the_automatic_download(automatic, server, db_session):
    await automatic.reads(3)

    assert await automatic.passes() == []
    assert await get_setting(db_session, "subtitle_auto.last_check") == ""


async def test_a_subtitle_somebody_deleted_does_not_come_back(automatic, server):
    """It was downloaded, then thrown away: only the other language is still wanted."""
    automatic.finds.return_value = FOUND
    await automatic.settled("fre", "eng")
    server.titles["films"].append(film(3))

    for _ in range(4):
        await _a_day_later(automatic)

    assert automatic.languages == ["fr", "en"]


async def test_an_id_that_was_another_title_s_says_nothing_of_this_one(automatic, server, db_session):
    """The media server was installed again: what was downloaded under that id was for another film."""
    await automatic.settled()
    db_session.add(SubtitleDownload(
        emby_item_id="f3", media_name="Another Movie", os_file_id=1, language="fr", destination="/media/a.srt",
        downloaded_at=automatic.at - DAY,
    ))
    await db_session.commit()
    server.titles["films"].append(film(3))
    await automatic.reads()

    assert await automatic.passes() == ["Test Movie 3"]


async def test_one_language_a_day(automatic, server):
    await automatic.settled("fre", "eng")
    server.titles["films"].append(film(3))
    automatic.finds.return_value = FOUND
    await automatic.reads()
    assert await automatic.passes() == ["Test Movie 3"]
    assert automatic.gives.await_args.args[2].endswith(".fr.srt")

    automatic.streams["Test Movie 3"] = [{"Type": "Subtitle", "Codec": "subrip", "Language": "fre"}]
    automatic.at += DAY
    await automatic.reads()
    await automatic.passes()

    assert automatic.gives.await_args.args[2].endswith(".en.srt")


async def test_a_language_nobody_has_does_not_hold_the_next_one_back(automatic, server):
    await automatic.settled("fre", "eng")
    server.titles["films"].append(film(3))
    automatic.finds.side_effect = lambda _query: FOUND if automatic.languages[-1] == "en" else {"results": []}
    await automatic.reads()
    await automatic.passes()

    assert automatic.languages == ["fr", "en"]
    assert automatic.gives.await_args.args[2].endswith(".en.srt")

    # Once it is there, the first one is still looked for.
    automatic.streams["Test Movie 3"] = [{"Type": "Subtitle", "Codec": "subrip", "Language": "eng"}]
    automatic.at += DAY
    await automatic.reads()
    await automatic.passes()
    assert automatic.languages == ["fr", "en", "fr"]


async def test_a_subtitle_the_media_server_does_not_show_does_not_hold_the_next_one_back(automatic, server):
    """The file is there, its name taken."""
    await automatic.settled("fre", "eng")
    server.titles["films"].append(film(3))
    automatic.finds.return_value = FOUND
    automatic.gives.side_effect = [{"error": "subtitle_exists"}, {"success": True, "remaining": 9}]
    await automatic.reads()
    await automatic.passes()

    assert automatic.languages == ["fr", "en"]


async def test_a_subtitle_deleted_before_the_arrival_is_noted_does_not_come_back(automatic, server, db_session):
    """Downloaded by hand, then thrown away, before the hourly reading."""
    await automatic.settled()
    server.titles["films"].append(film(3))
    db_session.add(SubtitleDownload(
        emby_item_id="f3", media_name="Test Movie 3", os_file_id=1, language="fr", destination="/media/a.srt",
        downloaded_at=automatic.at - timedelta(minutes=50),
    ))
    await db_session.commit()
    await automatic.reads()

    assert await automatic.passes() == []


async def test_sixty_films_at_once_are_all_looked_at(automatic, server):
    await automatic.settled()
    server.titles["films"] += [film(number) for number in range(100, 160)]
    await automatic.reads()

    assert [len(await automatic.passes()) for _ in range(3)] == [50, 10, 0]


async def test_a_stop_noted_under_a_clock_years_ahead_does_not_last_until_then(automatic, server):
    await automatic.settled()
    server.titles["films"].append(film(3))
    await automatic.reads()
    automatic.finds.return_value = {"error": "search_failed", "results": []}
    assert await automatic.passes(automatic.at + 5000 * DAY) == ["Test Movie 3"]

    automatic.at += DAY
    await automatic.reads()

    assert await automatic.passes() == ["Test Movie 3"]


@pytest.mark.parametrize(("days", "looked_at"), [(29, ["Test Movie 3"]), (31, [])])
async def test_a_title_waits_a_month_for_its_turn_and_no_longer(automatic, server, days, looked_at):
    await automatic.settled()
    server.titles["films"].append(film(3))
    await automatic.reads()

    automatic.at += days * DAY
    await automatic.reads()

    assert await automatic.passes() == looked_at
