"""What becomes of each episode of a series: in the libraries, missing from them, or still to come."""
from collections.abc import Collection, Mapping

from constants.tmdb_status import TMDB_TERMINAL_STATUSES


def _still_to_come(series: dict, held: Collection[tuple[int, int]], today: str) -> set[tuple[int, int | None]]:
    """The episodes that have not come out. TMDB dates neither those just announced nor some of long ago: one
    without a date is to come, unless the series ended, or a later one came out or is in the libraries."""
    places = {
        (season["season"], episode["episode"]): episode.get("air_date") or ""
        for season in series.get("seasons", ()) for episode in season.get("episodes", ())
    }
    ended = (series.get("status") or "").lower() in TMDB_TERMINAL_STATUSES
    last_out = max(
        ((season, number or 0) for (season, number), day in places.items() if (day and day <= today) or (season, number) in held),
        default=(0, 0),
    )
    return {
        (season, number) for (season, number), day in places.items()
        if (day > today if day else not ended and (season, number or 0) > last_out)
    }


def stamp_episodes(
    series: dict, held: Mapping[tuple[int, int], list[str]], today: str,
) -> tuple[int, int]:
    """Say it of each episode against what Emby holds right now, by season and number.

    Mutates ``series`` in place (episode status, audio languages, per-season
    totals) and returns its ``(missing, upcoming)`` counts.
    """
    to_come = _still_to_come(series, held, today)
    counts = {"present": 0, "upcoming": 0, "missing": 0}
    for season in series.get("seasons", []):
        episodes = season.get("episodes", [])
        for episode in episodes:
            place = (season["season"], episode["episode"])
            episode["status"] = "present" if place in held else "upcoming" if place in to_come else "missing"
            counts[episode["status"]] += 1
            episode.pop("audio_languages", None)
            if languages := held.get(place):
                episode["audio_languages"] = languages
        season["episode_count_emby"] = sum(episode["status"] == "present" for episode in episodes)
        season["all_present"] = season["episode_count_emby"] == len(episodes)
    return counts["missing"], counts["upcoming"]
