import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from freezegun import freeze_time

from custom_components.trakt_tv.apis.trakt import TraktApi
from custom_components.trakt_tv.const import API_HOST
from custom_components.trakt_tv.exception import TraktRateLimitException
from custom_components.trakt_tv.utils import cache_insert, cache_prune

from .test_pagination import FakeResponse, build_api, medias

PROGRESS = {"aired": 2, "completed": 1, "next_episode": {"season": 1, "number": 2}}


class FakeTrakt:
    """A Trakt server with watched shows, optionally rate limiting the progress."""

    def __init__(self, shows: list[dict[str, Any]]) -> None:
        self.shows = shows
        self.rate_limited = False
        self.paths: list[str] = []

    async def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        path = url.removeprefix(f"{API_HOST}/").split("?")[0]
        self.paths.append(path)
        if path == "sync/watched/shows":
            return FakeResponse([dict(show) for show in self.shows])
        if path.startswith("users/hidden/"):
            return FakeResponse([])
        if self.rate_limited:
            return FakeResponse("slow down", {"Retry-After": "300"}, status=429)
        if path.endswith("/progress/watched"):
            return FakeResponse(PROGRESS)
        return FakeResponse({"first_aired": None})

    def show_paths(self) -> list[str]:
        return [path for path in self.paths if path.startswith("shows/")]


def watched_shows(count: int) -> list[dict[str, Any]]:
    return [
        {**show, "last_watched_at": "2026-01-01T00:00:00.000Z"}
        for show in medias("show", count)
    ]


def test_unchanged_shows_are_not_requested_again() -> None:
    trakt = FakeTrakt(watched_shows(20))
    api = build_api(trakt)

    with freeze_time("2026-01-02") as clock:
        first = asyncio.run(api.fetch_watched([]))
        assert len(trakt.show_paths()) == 40

        clock.tick(16 * 60)
        trakt.paths.clear()
        second = asyncio.run(api.fetch_watched([]))

    assert trakt.show_paths() == []
    assert second == first


def test_only_the_show_watched_since_is_requested_again() -> None:
    trakt = FakeTrakt(watched_shows(20))
    api = build_api(trakt)
    asyncio.run(api.fetch_watched([]))

    trakt.paths.clear()
    trakt.shows[4]["last_watched_at"] = "2026-01-02T00:00:00.000Z"
    asyncio.run(api.fetch_watched([]))

    assert trakt.show_paths() == ["shows/5/progress/watched"]


def test_requests_stop_until_the_end_of_the_rate_limit() -> None:
    trakt = FakeTrakt(watched_shows(50))
    trakt.rate_limited = True
    api = build_api(trakt)

    with freeze_time("2026-01-02") as clock:
        with pytest.raises(TraktRateLimitException):
            asyncio.run(api.fetch_watched([]))
        # Only the requests already in flight are sent after the first 429.
        assert len(trakt.show_paths()) <= 4

        # The limit still applies when Home Assistant sets up the integration again.
        trakt.paths.clear()
        api = TraktApi(trakt, api.oauth_session, api.hass)
        with pytest.raises(TraktRateLimitException):
            asyncio.run(api.fetch_watched([]))
        assert trakt.paths == []

        clock.tick(301)
        trakt.rate_limited = False
        assert len(asyncio.run(api.fetch_watched([]))) == 50


def test_user_and_all_calendars_are_cached_separately() -> None:
    responses = [FakeResponse(["mine"]), FakeResponse(["everyone"])]
    web_session = SimpleNamespace(request=AsyncMock(side_effect=responses))
    api = build_api(web_session)

    async def fetch(all_medias: bool) -> Any:
        return await api.fetch_calendar("shows", "2026-01-01", 33, all_medias)

    assert asyncio.run(fetch(False)) == ["mine"]
    assert asyncio.run(fetch(True)) == ["everyone"]
    assert asyncio.run(fetch(False)) == ["mine"]


def test_cache_prune_removes_only_old_values() -> None:
    cache: dict[str, Any] = {}
    with freeze_time("2026-01-02") as clock:
        cache_insert(cache, "old", 1)
        clock.tick(3601)
        cache_insert(cache, "recent", 2)
        cache_prune(cache)

    assert set(cache) == {"recent", "recent_time"}
