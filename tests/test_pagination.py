import asyncio
import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

from custom_components.trakt_tv.apis.trakt import TraktApi
from custom_components.trakt_tv.const import API_HOST, DOMAIN
from custom_components.trakt_tv.models.kind import TraktKind
from custom_components.trakt_tv.models.media import Movie, Show


class FakeResponse:
    def __init__(
        self, body: Any, headers: dict[str, str] | None = None, status: int = 200
    ) -> None:
        self.body = body
        self.headers = headers or {}
        self.status = status
        self.ok = status == 200

    async def __aenter__(self) -> "FakeResponse":
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def text(self) -> str:
        return json.dumps(self.body)


class FakeTrakt:
    """A Trakt server capping the page size and repeating the last page."""

    def __init__(self, items: dict[str, list[Any]], max_page_size: int = 250) -> None:
        self.items = items
        self.max_page_size = max_page_size
        self.urls: list[str] = []

    async def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        self.urls.append(url)
        parts = urlsplit(url.removeprefix(f"{API_HOST}/"))
        query = parse_qs(parts.query)
        items = self.items.get(parts.path, [])
        limit = min(int(query.get("limit", ["100"])[0]), self.max_page_size)
        page_count = -(-len(items) // limit)
        page = min(int(query.get("page", ["1"])[0]), max(page_count, 1))
        return FakeResponse(
            items[(page - 1) * limit : page * limit],
            {"X-Pagination-Page-Count": str(page_count)},
        )


def build_api(web_session: Any, sensors: dict[str, Any] | None = None) -> TraktApi:
    configuration = {
        "client_id": "client",
        "language": "en",
        "timezone": "UTC",
        "sensors": sensors or {},
    }
    hass = SimpleNamespace(data={DOMAIN: {"configuration": configuration}})
    oauth_session = SimpleNamespace(valid_token=True, token={"access_token": "token"})
    return TraktApi(web_session, oauth_session, hass)


def medias(identifier: str, count: int) -> list[dict[str, Any]]:
    return [
        {
            "type": identifier,
            identifier: {
                "title": f"Title {trakt_id}",
                "ids": {"trakt": trakt_id, "slug": f"slug-{trakt_id}"},
            },
        }
        for trakt_id in range(1, count + 1)
    ]


def test_all_pages_are_requested_when_trakt_applies_a_lower_limit() -> None:
    trakt = FakeTrakt({"items": list(range(280))}, max_page_size=100)

    items = asyncio.run(build_api(trakt).request_all_pages("items?type=show"))

    assert items == list(range(280))
    assert trakt.urls == [
        f"{API_HOST}/items?type=show&page={page}&limit=250" for page in (1, 2, 3)
    ]


def test_single_page_is_requested_without_pagination_headers() -> None:
    web_session = SimpleNamespace(request=AsyncMock(return_value=FakeResponse([1, 2])))

    items = asyncio.run(build_api(web_session).request_all_pages("items"))

    assert items == [1, 2]
    assert web_session.request.await_count == 1


def test_pagination_survives_a_rate_limited_page() -> None:
    headers = {"X-Pagination-Page-Count": "2"}
    responses = [
        FakeResponse([1], headers),
        FakeResponse("slow down", {"Retry-After": "1"}, status=429),
        FakeResponse([2], headers),
    ]
    web_session = SimpleNamespace(request=AsyncMock(side_effect=responses))

    with patch("custom_components.trakt_tv.apis.trakt.sleep", new=AsyncMock()):
        items = asyncio.run(build_api(web_session).request_all_pages("items"))

    assert items == [1, 2]


def test_next_to_watch_uses_every_watched_and_hidden_show() -> None:
    shows = medias("show", 300)
    trakt = FakeTrakt(
        {"sync/watched/shows": shows, "users/hidden/dropped": shows[:260]}
    )
    api = build_api(trakt)
    api.fetch_show_progress = AsyncMock(
        return_value={
            "aired": 2,
            "completed": 1,
            "next_episode": {"season": 1, "number": 2},
        }
    )
    api.fetch_show_informations = AsyncMock(return_value={"first_aired": None})

    watched = asyncio.run(api.fetch_watched([], excluded_finished=True))

    assert [show["show"]["ids"]["trakt"] for show in watched] == list(range(261, 301))


def test_watchlist_only_unwatched_uses_every_page() -> None:
    sensors = {
        "watchlist": {
            identifier: {
                "only_unwatched": True,
                "only_released": False,
                "max_medias": 500,
                "sort_by": "released",
            }
            for identifier in ("movie", "show")
        }
    }
    items = {}
    for identifier in ("movie", "show"):
        entries = medias(identifier, 600)
        items[f"users/me/watchlist/{identifier}s/released"] = entries
        items[f"sync/watched/{identifier}s"] = entries[:280]
        items[f"sync/collection/{identifier}s"] = entries[280:560]
    api = build_api(FakeTrakt(items), sensors)

    with patch.object(Movie, "get_more_information", new=AsyncMock()), patch.object(
        Show, "get_more_information", new=AsyncMock()
    ):
        watchlist = asyncio.run(api.fetch_watchlist())

    for kind in (TraktKind.MOVIE, TraktKind.SHOW):
        assert {media.ids.trakt for media in watchlist[kind].items} == set(
            range(561, 601)
        )


def test_list_uses_every_page() -> None:
    entries = medias("movie", 280)
    api = build_api(FakeTrakt({"users/me/watchlist": entries}))

    items = asyncio.run(
        api.fetch_list("lists/{list_id}/items", "watchlist", True, 10, "")
    )

    assert items == entries
