"""Fixtures shared by the tests."""

import time
from collections.abc import Awaitable, Callable, Iterator
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.trakt_tv.const import DOMAIN

from .fake_trakt import FakeTrakt

type SetupAccount = Callable[..., Awaitable[MockConfigEntry]]


@pytest.fixture
def trakt() -> Iterator[FakeTrakt]:
    """Replace the session of Home Assistant by a fake Trakt server."""
    fake_trakt = FakeTrakt()
    with patch(
        "custom_components.trakt_tv.async_get_clientsession", return_value=fake_trakt
    ):
        yield fake_trakt


@pytest.fixture
def setup_account(hass: HomeAssistant, trakt: FakeTrakt) -> SetupAccount:
    """Return a function setting up an account in Home Assistant."""

    async def setup(sensors: dict[str, Any], name: str = "client") -> MockConfigEntry:
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="Trakt",
            entry_id=f"entry_{name}",
            unique_id=name,
            data={
                "auth_implementation": DOMAIN,
                "client_id": name,
                "token": {
                    "access_token": f"token_{name}",
                    "refresh_token": "refresh",
                    "expires_at": time.time() + 10**6,
                    "expires_in": 10**6,
                },
            },
        )
        config = {DOMAIN: {"timezone": "UTC", "sensors": sensors}}
        assert await async_setup_component(hass, DOMAIN, config)
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return setup
