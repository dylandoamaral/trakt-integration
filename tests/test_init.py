from asyncio import Event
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
from .fake_trakt import FakeResponse, FakeTrakt, build_items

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


async def test_setup_is_retried_from_the_cache_when_rate_limited_for_too_long(
    hass: HomeAssistant,
    trakt: FakeTrakt,
    setup_account: SetupAccount,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trakt.answers["sync/watched/shows"] = build_items("show", 2)
    for trakt_id in (1, 2):
        trakt.answers[f"shows/{trakt_id}/progress/watched"] = {
            "aired": 2,
            "completed": 1,
            "next_episode": {"season": 1, "number": 2},
        }
        trakt.answers[f"shows/{trakt_id}/seasons/1/episodes/2"] = {
            "season": 1,
            "number": 2,
            "title": "Episode",
            "ids": {"trakt": trakt_id},
        }
    answer = trakt.request

    async def limit_second_show(
        method: str, url: str, headers: dict[str, str]
    ) -> FakeResponse:
        if "shows/2/progress" in url:
            return FakeResponse("slow down", {"Retry-After": "1"}, status=429)
        return await answer(method, url, headers)

    async def sleep_forever(seconds: float) -> None:
        await Event().wait()

    with monkeypatch.context() as patch:
        patch.setattr(trakt, "request", limit_second_show)
        patch.setattr("custom_components.trakt_tv.api.client.sleep", sleep_forever)
        patch.setattr("custom_components.trakt_tv.coordinator.SETUP_TIMEOUT", 0.1)
        entry = await setup_account({"next_to_watch": {"all": {}}})
    assert entry.state == ConfigEntryState.SETUP_RETRY

    trakt.urls.clear()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state == ConfigEntryState.LOADED
    assert "shows/2/progress/watched" in trakt.paths
    assert "shows/1/progress/watched" not in trakt.paths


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
