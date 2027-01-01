import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from aiohttp import ClientConnectionError, ClientError, ClientResponseError
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.exceptions import ConfigEntryAuthFailed

from custom_components.trakt_tv.apis.trakt import TraktApi
from custom_components.trakt_tv.config_flow import OAuth2FlowHandler
from custom_components.trakt_tv.const import DOMAIN
from custom_components.trakt_tv.exception import TraktException


def build_api(refresh_error: ClientError) -> TraktApi:
    """Build an API with an expired token that can't be refreshed."""
    sensors = {
        "watchlist": {"movie": {}, "show": {}},
        "next_to_watch": {"all": {}, "only_aired": {}},
        "stats": ["all"],
    }
    configuration = {"client_id": "client", "sensors": sensors}
    hass = SimpleNamespace(data={DOMAIN: {"configuration": configuration}})
    oauth_session = SimpleNamespace(
        valid_token=False,
        token={"access_token": "expired"},
        async_ensure_token_valid=AsyncMock(side_effect=refresh_error),
    )
    return TraktApi(SimpleNamespace(request=AsyncMock()), oauth_session, hass)


def token_error(status: int) -> ClientResponseError:
    return ClientResponseError(Mock(), (), status=status)


@pytest.mark.parametrize("status", [400, 401])
def test_rejected_refresh_token_asks_to_sign_in_again(status: int) -> None:
    api = build_api(token_error(status))

    with pytest.raises(ConfigEntryAuthFailed):
        asyncio.run(api.retrieve_data())

    assert api.oauth_session.async_ensure_token_valid.await_count == 1
    assert api.web_session.request.await_count == 0


@pytest.mark.parametrize(
    "error",
    [token_error(403), token_error(429), token_error(503), ClientConnectionError()],
)
def test_temporary_refresh_error_only_fails_the_update(error: ClientError) -> None:
    api = build_api(error)

    with pytest.raises(TraktException):
        asyncio.run(api.retrieve_data())

    assert api.oauth_session.async_ensure_token_valid.await_count == 1
    assert api.web_session.request.await_count == 0


def test_signing_in_again_updates_the_existing_entry() -> None:
    entry = SimpleNamespace(data={"client_id": "client", "token": "rejected"})
    flow = OAuth2FlowHandler()
    flow.context = {"source": SOURCE_REAUTH}
    data = {"auth_implementation": DOMAIN, "token": "new"}

    with patch.object(flow, "_get_reauth_entry", return_value=entry), patch.object(
        flow, "async_update_reload_and_abort"
    ) as update_entry:
        asyncio.run(flow.async_oauth_create_entry(data))

    update_entry.assert_called_once_with(entry, data_updates=data)
