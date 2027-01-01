from datetime import timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.trakt_tv.coordinator import UPDATE_INTERVAL
from custom_components.trakt_tv.models.media import FIRST_ITEM

from .conftest import SetupAccount
from .fake_trakt import FakeTrakt, build_items, build_media

# Every sensor, with its unique id, icon and unit. Changing an entity id or a unique id
# breaks the dashboards of the users.
SENSORS = {
    "all_upcoming_shows": ("all_upcoming_show", "mdi:calendar", "shows"),
    "anticipated_movies": ("anticipated_movie", "mdi:movie", "movies"),
    "anticipated_shows": ("anticipated_show", "mdi:television", "shows"),
    "collection_movies": ("collection_movie", "mdi:movie", "movies"),
    "collection_shows": ("collection_show", "mdi:television", "shows"),
    "list_my_list": ("lists_lists_my_list", "mdi:view-list", "medias"),
    "next_to_watch_all": ("all_all", "mdi:calendar", "shows"),
    "next_to_watch_only_aired": (
        "only_aired_only_aired",
        "mdi:calendar",
        "shows",
    ),
    "next_to_watch_only_upcoming": (
        "only_upcoming_only_upcoming",
        "mdi:calendar",
        "shows",
    ),
    "recommendation_movies": ("recommendation_movie", "mdi:movie", "movies"),
    "recommendation_shows": ("recommendation_show", "mdi:movie", "shows"),
    "stats_movies_plays": ("stats_movies_plays", "mdi:chart-line", "movies"),
    "upcoming_dvd": ("upcoming_dvd", "mdi:calendar", "dvd"),
    "upcoming_movies": ("upcoming_movie", "mdi:calendar", "movies"),
    "upcoming_new_shows": ("upcoming_new_show", "mdi:calendar", "shows"),
    "upcoming_premieres": ("upcoming_premiere", "mdi:calendar", "shows"),
    "upcoming_shows": ("upcoming_show", "mdi:calendar", "shows"),
    "watchlist_movies": ("watchlist_movie", "mdi:movie", "movies"),
    "watchlist_shows": ("watchlist_show", "mdi:television", "shows"),
}


def get_titles(hass: HomeAssistant, entity_id: str) -> list[str]:
    state = hass.states.get(entity_id)
    assert state is not None
    template, *medias = state.attributes["data"]
    assert template == FIRST_ITEM
    assert state.state == str(len(medias))
    return [media["title"] for media in medias]


async def test_every_sensor(
    hass: HomeAssistant, trakt: FakeTrakt, setup_account: SetupAccount
) -> None:
    both: dict[str, Any] = {"movie": {}, "show": {}}
    trakt.answers["users/me/stats"] = {"movies": {"plays": 5}}

    entry = await setup_account(
        {
            "upcoming": {**both, "new_show": {}, "premiere": {}, "dvd": {}},
            "all_upcoming": {"show": {}},
            "recommendation": both,
            "anticipated": both,
            "next_to_watch": {"all": {}, "only_aired": {}, "only_upcoming": {}},
            "watchlist": both,
            "collection": both,
            "lists": [{"list_id": "1", "friendly_name": "My List"}],
            "stats": ["all"],
        }
    )

    sensors = {}
    for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        state = hass.states.get(entity.entity_id)
        assert state is not None
        sensors[entity.entity_id.removeprefix("sensor.trakt_")] = (
            entity.unique_id.removeprefix(f"{entry.entry_id}_"),
            state.attributes["icon"],
            state.attributes["unit_of_measurement"],
        )
    assert sensors == SENSORS


async def test_collection_keeps_the_order_of_trakt(
    hass: HomeAssistant, trakt: FakeTrakt, setup_account: SetupAccount
) -> None:
    trakt.answers["sync/collection/movies"] = [
        {"movie": build_media(2, released="2022-01-01")},
        {"movie": build_media(1, released="2021-01-01")},
    ]

    await setup_account({"collection": {"movie": {}}})

    titles = get_titles(hass, "sensor.trakt_collection_movies")
    assert titles == ["Title 2", "Title 1"]


@pytest.mark.parametrize(
    ("sort_order", "expected"),
    [("asc", ["Title 1", "Title 2"]), ("desc", ["Title 3", "Title 2"])],
)
async def test_list_is_sorted_then_limited(
    hass: HomeAssistant,
    trakt: FakeTrakt,
    setup_account: SetupAccount,
    sort_order: str,
    expected: list[str],
) -> None:
    items = build_items("movie", 3)
    trakt.answers["lists/1/items"] = [
        {**items[index], "rank": index} for index in (1, 2, 0)
    ]
    options = {"list_id": "1", "friendly_name": "Ranked", "max_medias": 2}

    await setup_account({"lists": [{**options, "sort_order": sort_order}]})

    assert get_titles(hass, "sensor.trakt_list_ranked") == expected


async def test_invalid_list_has_no_data(
    hass: HomeAssistant, setup_account: SetupAccount
) -> None:
    await setup_account({"lists": [{"list_id": "name", "friendly_name": "Invalid"}]})

    state = hass.states.get("sensor.trakt_list_invalid")
    assert state is not None
    assert state.state == "0"
    assert state.attributes["data"] == []


async def test_only_the_configured_stats_are_created_and_updated(
    hass: HomeAssistant,
    trakt: FakeTrakt,
    setup_account: SetupAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    trakt.answers["users/me/stats"] = {"movies": {"plays": 5, "watched": 4}}
    await setup_account({"stats": ["movies_plays"]})

    assert hass.states.async_entity_ids("sensor") == ["sensor.trakt_stats_movies_plays"]

    trakt.answers["users/me/stats"] = {"movies": {"plays": 6, "watched": 4}}
    freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    state = hass.states.get("sensor.trakt_stats_movies_plays")
    assert state is not None
    assert state.state == "6"


async def test_list_mixing_movies_and_shows_sorted_by_released(
    hass: HomeAssistant, trakt: FakeTrakt, setup_account: SetupAccount
) -> None:
    trakt.answers["lists/1/items"] = [
        {"type": "movie", "movie": build_media(1)},
        {"type": "show", "show": build_media(2)},
    ]
    options = {"list_id": "1", "friendly_name": "Mixed", "sort_by": "released"}

    await setup_account({"lists": [options]})

    assert get_titles(hass, "sensor.trakt_list_mixed") == ["Title 1", "Title 2"]
