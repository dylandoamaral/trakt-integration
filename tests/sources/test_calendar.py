from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from freezegun import freeze_time

from custom_components.trakt_tv.exception import (
    TraktException,
    TraktRateLimitException,
)
from custom_components.trakt_tv.models.media import Media
from custom_components.trakt_tv.sources import fetch_data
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

    assert [media.ids.trakt for media in upcoming["movie"]] == [2, 3, 4]


@freeze_time("2026-01-10")
@pytest.mark.parametrize(
    ("fetch", "source", "root"),
    [(fetch_upcoming, "upcoming", "my"), (fetch_all_upcoming, "all_upcoming", "all")],
)
async def test_released_medias_do_not_use_the_slots_of_the_upcoming_ones(
    fetch: Callable[..., Awaitable[dict[str, list[Media]]]], source: str, root: str
) -> None:
    released = [movie(trakt_id, "2026-01-09") for trakt_id in range(1, 4)]
    upcoming = [movie(trakt_id, "2026-01-12") for trakt_id in range(4, 8)]
    trakt = FakeTrakt({f"calendars/{root}/movies/2026-01-09/30": released + upcoming})
    configuration = build_configuration({source: {"movie": {"max_medias": 3}}})

    medias = await fetch(build_client(trakt), configuration)

    assert [media.ids.trakt for media in medias["movie"]] == [4, 5, 6]
    # Only the displayed medias are requested to TMDB
    assert {path.split("/")[1] for path in trakt.tmdb.paths} == {"4", "5", "6"}


@freeze_time("2026-01-10")
async def test_all_upcoming_uses_the_calendar_of_everyone() -> None:
    trakt = FakeTrakt()
    sensors: dict[str, Any] = {"all_upcoming": {"new_show": {}}}

    upcoming = await fetch_all_upcoming(
        build_client(trakt), build_configuration(sensors)
    )

    assert upcoming == {"new_show": []}
    assert trakt.urls == ["calendars/all/shows/new/2026-01-09/30?extended=full"]


@freeze_time("2026-01-10")
@pytest.mark.parametrize(
    ("source", "root"), [("upcoming", "my"), ("all_upcoming", "all")]
)
async def test_missing_calendar_does_not_break_the_other_sensors(
    source: str, root: str, caplog: pytest.LogCaptureFixture
) -> None:
    trakt = FakeTrakt(
        {f"calendars/{root}/movies/2026-01-09/30": [movie(1, "2026-01-12")]}
    )
    trakt.not_found_paths = (f"calendars/{root}/dvd/",)
    sensors: dict[str, Any] = {source: {"dvd": {}, "movie": {}}}

    data = await fetch_data(build_client(trakt), build_configuration(sensors))

    assert data.medias[source]["dvd"] == []
    assert [media.ids.trakt for media in data.medias[source]["movie"]] == [1]
    assert f"Skipping calendar {root}/dvd" in caplog.text


async def test_rate_limited_calendar_fails_the_refresh() -> None:
    trakt = FakeTrakt()
    trakt.rate_limited_paths = ("calendars/my/dvd/",)

    with pytest.raises(TraktRateLimitException):
        await fetch_calendar(build_client(trakt), "my", "dvd", "2026-01-01", 33)


async def test_unavailable_calendar_fails_the_refresh() -> None:
    trakt = FakeTrakt()
    trakt.status = 503

    with pytest.raises(TraktException, match="HTTP 503"):
        await fetch_calendar(build_client(trakt), "my", "dvd", "2026-01-01", 33)
