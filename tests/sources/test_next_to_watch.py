from typing import Any

import pytest
from freezegun import freeze_time

from custom_components.trakt_tv.exception import TraktRateLimitException
from custom_components.trakt_tv.sources.next_to_watch import (
    fetch_next_to_watch,
    fetch_watched,
)

from ..fake_trakt import FakeTrakt, build_client, build_configuration, build_items


def build_trakt(
    count: int, finished: tuple[int, ...] = (), first_aired: str | None = None
) -> FakeTrakt:
    """Build a server with watched shows, the next episode being always the second."""
    shows = [
        {**show, "last_watched_at": "2026-01-01T00:00:00.000Z"}
        for show in build_items("show", count)
    ]
    answers: dict[str, Any] = {"sync/watched/shows": shows}
    for trakt_id in range(1, count + 1):
        answers[f"shows/{trakt_id}/progress/watched"] = (
            {"aired": 2, "completed": 2, "next_episode": None}
            if trakt_id in finished
            else {
                "aired": 2,
                "completed": 1,
                "next_episode": {"season": 1, "number": 2},
            }
        )
        answers[f"shows/{trakt_id}/seasons/1/episodes/2"] = {
            "season": 1,
            "number": 2,
            "title": "Second",
            "ids": {"trakt": 1000 + trakt_id},
            "first_aired": first_aired,
        }
    return FakeTrakt(answers)


def show_paths(trakt: FakeTrakt) -> list[str]:
    return [path for path in trakt.paths if path.startswith("shows/")]


def trakt_ids(shows: list[dict[str, Any]]) -> list[int]:
    return [show["show"]["ids"]["trakt"] for show in shows]


async def test_every_watched_and_hidden_show_is_used() -> None:
    trakt = build_trakt(300)
    trakt.answers["users/hidden/dropped"] = build_items("show", 260)

    watched = await fetch_watched(build_client(trakt), [], exclude_finished=True)

    assert trakt_ids(watched) == list(range(261, 301))


async def test_excluded_and_finished_shows_are_skipped() -> None:
    trakt = build_trakt(3, finished=(2,))

    watched = await fetch_watched(
        build_client(trakt), ["slug-1"], exclude_finished=True
    )

    assert trakt_ids(watched) == [3]


@pytest.mark.parametrize("exclude_finished", [True, False])
@pytest.mark.parametrize("completed", [1, 2])
async def test_shows_without_next_episode_are_skipped_silently(
    completed: int, exclude_finished: bool, caplog: pytest.LogCaptureFixture
) -> None:
    trakt = build_trakt(2)
    trakt.answers["shows/1/progress/watched"] = {
        "aired": 2,
        "completed": completed,
        "next_episode": None,
    }

    watched = await fetch_watched(
        build_client(trakt), [], exclude_finished=exclude_finished
    )

    assert trakt_ids(watched) == [2]
    assert "can't be extracted" not in caplog.text


async def test_invalid_show_does_not_hide_the_others(
    caplog: pytest.LogCaptureFixture,
) -> None:
    trakt = build_trakt(2)
    trakt.answers["shows/1/progress/watched"] = {"aired": 2, "completed": 1}

    watched = await fetch_watched(build_client(trakt), [], exclude_finished=True)

    assert trakt_ids(watched) == [2]
    assert "Show slug-1 can't be extracted" in caplog.text


@freeze_time("2026-01-10")
@pytest.mark.parametrize(
    ("first_aired", "expected"),
    [
        ("2026-01-09T00:00:00.000Z", {"all": 1, "only_aired": 1, "only_upcoming": 0}),
        ("2026-01-11T00:00:00.000Z", {"all": 1, "only_aired": 0, "only_upcoming": 1}),
        (None, {"all": 1, "only_aired": 0, "only_upcoming": 0}),
    ],
)
async def test_kinds_depend_on_the_air_date(
    first_aired: str | None, expected: dict[str, int]
) -> None:
    trakt = build_trakt(1, first_aired=first_aired)
    sensors: dict[str, Any] = {
        "next_to_watch": {identifier: {} for identifier in expected}
    }

    medias = await fetch_next_to_watch(
        build_client(trakt), build_configuration(sensors)
    )

    assert {kind: len(shows) for kind, shows in medias.items()} == expected


async def test_sensors_share_the_requests() -> None:
    trakt = build_trakt(6)
    sensors: dict[str, Any] = {
        "next_to_watch": {"all": {}, "only_aired": {}, "only_upcoming": {}}
    }

    await fetch_next_to_watch(build_client(trakt), build_configuration(sensors))

    assert trakt.paths.count("sync/watched/shows") == 1
    assert len(trakt.urls) == len(set(trakt.urls))


async def test_each_sensor_keeps_its_own_filters() -> None:
    trakt = build_trakt(4, first_aired="2100-01-01T00:00:00.000Z")
    # Up-to-date with the show 4, whose next episode is not aired yet
    trakt.answers["shows/4/progress/watched"]["completed"] = 2
    sensors: dict[str, Any] = {
        "next_to_watch": {
            "all": {"exclude": ["slug-1", "slug-2"]},
            "only_upcoming": {"exclude": ["slug-1", "slug-3"]},
        }
    }

    medias = await fetch_next_to_watch(
        build_client(trakt), build_configuration(sensors)
    )

    assert {
        kind: [show.ids.trakt for show in shows] for kind, shows in medias.items()
    } == {"all": [3], "only_upcoming": [2, 4]}
    # The show excluded by every sensor is not requested
    assert not [path for path in trakt.paths if path.startswith("shows/1/")]


async def test_sensors_do_not_share_their_medias() -> None:
    trakt = build_trakt(1, first_aired="2100-01-01T00:00:00.000Z")
    sensors: dict[str, Any] = {"next_to_watch": {"all": {}, "only_upcoming": {}}}

    medias = await fetch_next_to_watch(
        build_client(trakt), build_configuration(sensors)
    )

    assert medias["all"][0] == medias["only_upcoming"][0]
    assert medias["all"][0] is not medias["only_upcoming"][0]


async def test_unchanged_shows_are_not_requested_again() -> None:
    trakt = build_trakt(20)
    client = build_client(trakt)

    with freeze_time("2026-01-02") as clock:
        first = await fetch_watched(client, [], exclude_finished=False)
        assert len(show_paths(trakt)) == 40

        clock.tick(16 * 60)
        trakt.urls.clear()
        second = await fetch_watched(client, [], exclude_finished=False)

    assert show_paths(trakt) == []
    assert second == first


async def test_only_the_show_watched_since_is_requested_again() -> None:
    trakt = build_trakt(20)
    client = build_client(trakt)
    await fetch_watched(client, [], exclude_finished=False)

    trakt.urls.clear()
    shows = trakt.answers["sync/watched/shows"]
    shows[4]["last_watched_at"] = "2026-01-02T00:00:00.000Z"
    await fetch_watched(client, [], exclude_finished=False)

    assert show_paths(trakt) == ["shows/5/progress/watched"]


async def test_requests_stop_until_the_end_of_the_rate_limit() -> None:
    trakt = build_trakt(50)
    trakt.rate_limited_paths = ("shows/",)
    client = build_client(trakt)

    with freeze_time("2026-01-02") as clock:
        with pytest.raises(TraktRateLimitException):
            await fetch_watched(client, [], exclude_finished=False)
        # Only the requests already in flight are sent after the first 429.
        assert len(show_paths(trakt)) <= 4

        # The limit still applies when Home Assistant sets up the integration again.
        trakt.urls.clear()
        client = build_client(trakt, client.state)
        with pytest.raises(TraktRateLimitException):
            await fetch_watched(client, [], exclude_finished=False)
        assert trakt.urls == []

        clock.tick(301)
        trakt.rate_limited_paths = ()
        assert len(await fetch_watched(client, [], exclude_finished=False)) == 50
