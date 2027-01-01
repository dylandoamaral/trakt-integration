import asyncio
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, Mock, patch

import pytest
from aiohttp import ClientConnectionError, ClientError, ClientResponseError
from homeassistant.exceptions import ConfigEntryAuthFailed

from custom_components.trakt_tv.api.client import (
    MAX_RETRIES,
    ClientState,
    TraktClient,
)
from custom_components.trakt_tv.exception import (
    TraktException,
    TraktRateLimitException,
)
from custom_components.trakt_tv.sources import fetch_data

from ..fake_trakt import FakeResponse, FakeTrakt, build_client, build_configuration

CLIENT = "custom_components.trakt_tv.api.client"


class FakeClock:
    """A clock that only moves forward when the client sleeps."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        end = self.now + seconds
        # Let the other requests run before the time passes
        await asyncio.sleep(0)
        self.now = max(self.now, end)


@pytest.fixture
def clock() -> Iterator[FakeClock]:
    """Replace the clock of the client."""
    fake_clock = FakeClock()
    with (
        patch(f"{CLIENT}.time", fake_clock.time),
        patch(f"{CLIENT}.sleep", fake_clock.sleep),
    ):
        yield fake_clock


def rate_limit(retry_after: int) -> FakeResponse:
    return FakeResponse("slow down", {"Retry-After": str(retry_after)}, status=429)


def token_error(status: int) -> ClientResponseError:
    return ClientResponseError(Mock(), (), status=status)


async def refresh_with_expired_token(error: ClientError) -> tuple[AsyncMock, AsyncMock]:
    """Fetch data with a token that can't be refreshed, and return the mocks used."""
    refresh_token = AsyncMock(side_effect=error)
    request = AsyncMock()
    oauth_session = SimpleNamespace(
        valid_token=False,
        token={"access_token": "expired"},
        async_ensure_token_valid=refresh_token,
    )
    client = TraktClient(
        cast(Any, SimpleNamespace(request=request)),
        cast(Any, oauth_session),
        "client",
        ClientState(),
    )
    configuration = build_configuration(
        {
            "watchlist": {"movie": {}, "show": {}},
            "next_to_watch": {"all": {}, "only_aired": {}},
            "stats": ["all"],
        }
    )
    try:
        await fetch_data(client, configuration)
    finally:
        assert refresh_token.await_count == 1
        assert request.await_count == 0
    return refresh_token, request


@pytest.mark.parametrize("status", [400, 401])
async def test_rejected_refresh_token_asks_to_sign_in_again(status: int) -> None:
    with pytest.raises(ConfigEntryAuthFailed):
        await refresh_with_expired_token(token_error(status))


@pytest.mark.parametrize(
    "error",
    [token_error(403), token_error(429), token_error(503), ClientConnectionError()],
)
async def test_temporary_refresh_error_only_fails_the_update(
    error: ClientError,
) -> None:
    with pytest.raises(TraktException):
        await refresh_with_expired_token(error)


async def test_all_pages_are_requested_when_trakt_applies_a_lower_limit() -> None:
    trakt = FakeTrakt({"items": list(range(280))}, max_page_size=100)

    items = await build_client(trakt).get_all_pages("items?type=show")

    assert items == list(range(280))
    assert trakt.urls == [
        f"items?type=show&page={page}&limit=250" for page in (1, 2, 3)
    ]


async def test_single_page_is_requested_without_pagination_headers() -> None:
    web_session = SimpleNamespace(request=AsyncMock(return_value=FakeResponse([1, 2])))

    items = await build_client(web_session).get_all_pages("items")

    assert items == [1, 2]
    assert web_session.request.await_count == 1


async def test_pagination_survives_a_rate_limited_page(clock: FakeClock) -> None:
    headers = {"X-Pagination-Page-Count": "2"}
    responses = [FakeResponse([1], headers), rate_limit(1), FakeResponse([2], headers)]
    web_session = SimpleNamespace(request=AsyncMock(side_effect=responses))

    items = await build_client(web_session).get_all_pages("items")

    assert items == [1, 2]
    assert clock.sleeps == [3]


async def test_request_gives_up_after_too_many_retries(clock: FakeClock) -> None:
    web_session = SimpleNamespace(request=AsyncMock(return_value=rate_limit(1)))

    # A generic exception would only drop a show instead of failing the refresh
    with pytest.raises(TraktRateLimitException, match="Too many retries"):
        await build_client(web_session).request("get", "items")

    assert web_session.request.await_count == MAX_RETRIES + 1


async def test_other_requests_wait_for_the_end_of_a_short_rate_limit(
    clock: FakeClock,
) -> None:
    sent_at: list[float] = []

    async def answer(*args: Any, **kwargs: Any) -> FakeResponse:
        sent_at.append(clock.now)
        return rate_limit(10) if len(sent_at) == 1 else FakeResponse("ok")

    client = build_client(SimpleNamespace(request=answer))

    answers = await asyncio.gather(
        *(client.request("get", f"items/{i}") for i in range(3))
    )

    assert answers == ["ok"] * 3
    assert sent_at == [1000, 1012, 1012, 1012]


async def test_long_rate_limit_is_not_waited(clock: FakeClock) -> None:
    web_session = SimpleNamespace(request=AsyncMock(return_value=rate_limit(31)))

    with pytest.raises(TraktRateLimitException, match="next request allowed in 31s"):
        await build_client(web_session).request("get", "items")

    assert web_session.request.await_count == 1
    assert clock.sleeps == []


async def test_error_status_is_not_retried() -> None:
    trakt = FakeTrakt()
    trakt.status = 503

    with pytest.raises(TraktException, match="HTTP 503"):
        await build_client(trakt).request("get", "items")

    assert trakt.urls == ["items"]
