from datetime import timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.trakt_tv.api.client import TraktClient
from custom_components.trakt_tv.coordinator import UPDATE_INTERVAL
from custom_components.trakt_tv.data import DATA_TRAKT

from .conftest import SetupAccount
from .fake_trakt import FakeTrakt, build_items

COLLECTION: dict[str, Any] = {"collection": {"movie": {}}}


@pytest.fixture(autouse=True)
def collection(trakt: FakeTrakt) -> None:
    trakt.answers["sync/collection/movies"] = build_items("movie", 2)


async def refresh(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_setup_and_unload(
    hass: HomeAssistant, setup_account: SetupAccount
) -> None:
    entry = await setup_account(COLLECTION)
    assert entry.state == ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not hasattr(entry, "runtime_data")

    state = hass.states.get("sensor.trakt_collection_movies")
    assert state is not None
    assert state.state == STATE_UNAVAILABLE


async def test_setup_is_retried_when_trakt_is_unreachable(
    trakt: FakeTrakt, setup_account: SetupAccount
) -> None:
    trakt.status = 503

    entry = await setup_account(COLLECTION)

    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_data_is_refreshed_and_kept_when_trakt_is_unreachable(
    hass: HomeAssistant,
    trakt: FakeTrakt,
    setup_account: SetupAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup_account(COLLECTION)

    trakt.answers["sync/collection/movies"] = build_items("movie", 3)
    await refresh(hass, freezer)
    state = hass.states.get("sensor.trakt_collection_movies")
    assert state is not None
    assert state.state == "3"

    trakt.status = 503
    await refresh(hass, freezer)
    state = hass.states.get("sensor.trakt_collection_movies")
    assert state is not None
    assert state.state == "3"


async def test_rejected_token_starts_a_reauthentication(
    hass: HomeAssistant,
    trakt: FakeTrakt,
    setup_account: SetupAccount,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def reject_token(client: object) -> str:
        raise ConfigEntryAuthFailed

    monkeypatch.setattr(TraktClient, "async_get_access_token", reject_token)

    entry = await setup_account(COLLECTION)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == SOURCE_REAUTH


async def test_accounts_are_independent(
    hass: HomeAssistant,
    trakt: FakeTrakt,
    setup_account: SetupAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup_account(COLLECTION, "first")
    await setup_account(COLLECTION, "second")

    trakt.headers.clear()
    await refresh(hass, freezer)

    credentials = {
        (headers["trakt-api-key"], headers["Authorization"])
        for headers in trakt.headers
    }
    assert credentials == {
        ("first", "Bearer token_first"),
        ("second", "Bearer token_second"),
    }


async def test_removed_account_is_forgotten(
    hass: HomeAssistant, setup_account: SetupAccount
) -> None:
    entry = await setup_account(COLLECTION)
    assert list(hass.data[DATA_TRAKT].client_states) == [entry.entry_id]

    await hass.config_entries.async_remove(entry.entry_id)

    assert hass.data[DATA_TRAKT].client_states == {}
