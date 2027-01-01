"""Fake Trakt server, and helpers to build what it returns."""

import json
from types import SimpleNamespace
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

from custom_components.trakt_tv.api.client import ClientState, TraktClient
from custom_components.trakt_tv.configuration import Configuration
from custom_components.trakt_tv.const import API_HOST, DOMAIN
from custom_components.trakt_tv.schema import configuration_schema


class FakeResponse:
    """The part of an aiohttp response used by the client."""

    def __init__(
        self, body: Any, headers: dict[str, str] | None = None, status: int = 200
    ) -> None:
        self.body = body
        self.headers = headers or {}
        self.status = status
        self.ok = status < 400

    async def __aenter__(self) -> "FakeResponse":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def text(self) -> str:
        return json.dumps(self.body)

    async def json(self) -> Any:
        return self.body


class FakeTrakt:
    """
    A Trakt server capping the page size and repeating the last page.

    Answers are given by path. Lists are paginated when a page is requested.
    """

    def __init__(
        self, answers: dict[str, Any] | None = None, max_page_size: int = 250
    ) -> None:
        self.answers = answers or {}
        self.max_page_size = max_page_size
        self.rate_limited_paths: tuple[str, ...] = ()
        self.not_found_paths: tuple[str, ...] = ()
        self.status = 200
        self.urls: list[str] = []
        self.headers: list[dict[str, str]] = []

    @property
    def paths(self) -> list[str]:
        return [url.split("?")[0] for url in self.urls]

    async def request(
        self, method: str, url: str, headers: dict[str, str]
    ) -> FakeResponse:
        url = url.removeprefix(f"{API_HOST}/")
        self.urls.append(url)
        self.headers.append(headers)
        parts = urlsplit(url)
        query = parse_qs(parts.query)

        if self.status != 200:
            return FakeResponse("error", status=self.status)
        if self.rate_limited_paths and parts.path.startswith(self.rate_limited_paths):
            return FakeResponse("slow down", {"Retry-After": "300"}, status=429)

        if self.not_found_paths and parts.path.startswith(self.not_found_paths):
            return FakeResponse("not found", status=404)

        answer = self.answers.get(parts.path, [])
        if not isinstance(answer, list) or "page" not in query:
            return FakeResponse(answer)

        limit = min(int(query["limit"][0]), self.max_page_size)
        page_count = -(-len(answer) // limit)
        page = min(int(query["page"][0]), max(page_count, 1))
        return FakeResponse(
            answer[(page - 1) * limit : page * limit],
            {"X-Pagination-Page-Count": str(page_count)},
        )


def build_client(trakt: Any, state: ClientState | None = None) -> TraktClient:
    """Build a client signed in to a fake server."""
    oauth_session = SimpleNamespace(valid_token=True, token={"access_token": "token"})
    return TraktClient(
        trakt, cast(Any, oauth_session), "client", state or ClientState()
    )


def build_configuration(sensors: dict[str, Any]) -> Configuration:
    """Build a configuration with the default options of the schema."""
    conf = {DOMAIN: {"timezone": "UTC", "sensors": sensors}}
    return Configuration(configuration_schema(conf)[DOMAIN])


def build_media(trakt_id: int, **information: Any) -> dict[str, Any]:
    """Build a movie or a show."""
    return {
        "title": f"Title {trakt_id}",
        "ids": {"trakt": trakt_id, "slug": f"slug-{trakt_id}", "tmdb": trakt_id},
        **information,
    }


def build_items(identifier: str, count: int) -> list[dict[str, Any]]:
    """Build the items of a list, a collection, or a watchlist."""
    return [
        {"type": identifier, identifier: build_media(trakt_id)}
        for trakt_id in range(1, count + 1)
    ]
