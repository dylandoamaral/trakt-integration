from http import HTTPStatus
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.trakt_tv.const import DOMAIN, OAUTH2_AUTHORIZE, OAUTH2_TOKEN

REDIRECT_URI = "https://example.com/auth/external/callback"


@pytest.fixture(autouse=True)
async def setup_integration(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "auth", {})
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: {"timezone": "UTC"}})


async def sign_in(
    hass: HomeAssistant,
    flow_id: str,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Accept the application on Trakt, which redirects to Home Assistant."""
    state = config_entry_oauth2_flow._encode_jwt(
        hass, {"flow_id": flow_id, "redirect_uri": REDIRECT_URI}
    )
    browser = await hass_client_no_auth()
    response = await browser.get(f"/auth/external/callback?code=abcd&state={state}")
    assert response.status == HTTPStatus.OK

    aioclient_mock.post(
        OAUTH2_TOKEN,
        json={"access_token": "new", "refresh_token": "refresh", "expires_in": 3600},
    )


@pytest.mark.usefixtures("current_request_with_host")
@pytest.mark.parametrize("secret", [None, "secret"])
async def test_sign_in(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    secret: str | None,
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    credentials = {"client_id": "client"}
    if secret:
        credentials["client_secret"] = secret
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], credentials
    )
    assert result["type"] is FlowResultType.EXTERNAL_STEP
    assert result["url"].startswith(OAUTH2_AUTHORIZE)
    # Only the applications without a secret use PKCE
    assert ("code_challenge=" in result["url"]) is (secret is None)

    await sign_in(hass, result["flow_id"], hass_client_no_auth, aioclient_mock)
    with patch("custom_components.trakt_tv.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"])

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Trakt"
    assert result["data"]["token"]["access_token"] == "new"
    assert {key: result["data"][key] for key in credentials} == credentials


async def test_application_can_only_be_used_once(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id="client").add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data={"client_id": "client"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.usefixtures("current_request_with_host")
async def test_signing_in_again_updates_the_existing_entry(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="client",
        data={"client_id": "client", "token": {"access_token": "rejected"}},
    )
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    await sign_in(hass, result["flow_id"], hass_client_no_auth, aioclient_mock)
    with patch("custom_components.trakt_tv.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert hass.config_entries.async_entries(DOMAIN) == [entry]
    assert entry.data["client_id"] == "client"
    assert entry.data["token"]["access_token"] == "new"
