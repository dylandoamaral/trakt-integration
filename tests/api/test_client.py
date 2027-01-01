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
from custom_components.trakt_tv.exception import TraktException
from custom_components.trakt_tv.sources import fetch_data

from ..fake_trakt import FakeResponse, FakeTrakt, build_client, build_configuration

SLEEP = "custom_components.trakt_tv.api.client.sleep"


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


async def test_pagination_survives_a_rate_limited_page() -> None:
    headers = {"X-Pagination-Page-Count": "2"}
    responses = [
        FakeResponse([1], headers),
        FakeResponse("slow down", {"Retry-After": "1"}, status=429),
        FakeResponse([2], headers),
    ]
    web_session = SimpleNamespace(request=AsyncMock(side_effect=responses))

    with patch(SLEEP, new=AsyncMock()) as sleep:
        items = await build_client(web_session).get_all_pages("items")

    assert items == [1, 2]
    sleep.assert_awaited_once_with(3)


async def test_request_gives_up_after_too_many_retries() -> None:
    response = FakeResponse("slow down", {"Retry-After": "1"}, status=429)
    web_session = SimpleNamespace(request=AsyncMock(return_value=response))

    with (
        patch(SLEEP, new=AsyncMock()),
        pytest.raises(TraktException, match="Too many retries"),
    ):
        await build_client(web_session).request("get", "items")

    assert web_session.request.await_count == MAX_RETRIES + 1


async def test_error_status_is_not_retried() -> None:
    trakt = FakeTrakt()
    trakt.status = 503

    with pytest.raises(TraktException, match="HTTP 503"):
        await build_client(trakt).request("get", "items")

    assert trakt.urls == ["items"]
