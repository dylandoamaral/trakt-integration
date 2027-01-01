from typing import Any

from freezegun import freeze_time

from custom_components.trakt_tv.sources.calendar import (
    fetch_all_upcoming,
    fetch_calendar,
    fetch_upcoming,
)

from ..fake_trakt import FakeTrakt, build_client, build_configuration, build_media


def movie(trakt_id: int, released: str) -> dict[str, Any]:
    return {"released": released, "movie": build_media(trakt_id)}


async def test_user_and_all_calendars_are_cached_separately() -> None:
    trakt = FakeTrakt(
        {
            "calendars/my/shows/2026-01-01/33": ["mine"],
            "calendars/all/shows/2026-01-01/33": ["everyone"],
        }
    )
    client = build_client(trakt)

    for root, expected in (("my", "mine"), ("all", "everyone"), ("my", "mine")):
        calendar: list[Any] = await fetch_calendar(
            client, root, "shows", "2026-01-01", 33
        )
        assert calendar == [expected]

    assert len(trakt.urls) == 2


@freeze_time("2026-01-10")
async def test_upcoming_joins_the_calendars_and_hides_released_medias() -> None:
    trakt = FakeTrakt(
        {
            "calendars/my/movies/2026-01-09/33": [
                movie(1, "2026-01-09"),
                movie(2, "2026-01-12"),
            ],
            "calendars/my/movies/2026-02-11/7": [
                movie(3, "2026-02-12"),
                movie(4, "2026-02-13"),
            ],
        }
    )
    sensors = {"upcoming": {"movie": {"days_to_fetch": 40, "max_medias": 3}}}

    upcoming = await fetch_upcoming(build_client(trakt), build_configuration(sensors))

    assert [media.ids.trakt for media in upcoming["movie"]] == [2, 3]


@freeze_time("2026-01-10")
async def test_all_upcoming_uses_the_calendar_of_everyone() -> None:
    trakt = FakeTrakt()
    sensors: dict[str, Any] = {"all_upcoming": {"new_show": {}}}

    upcoming = await fetch_all_upcoming(
        build_client(trakt), build_configuration(sensors)
    )

    assert upcoming == {"new_show": []}
    assert trakt.urls == ["calendars/all/shows/new/2026-01-09/30"]
