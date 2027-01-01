import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.trakt_tv.apis.trakt import TraktApi
from custom_components.trakt_tv.const import DOMAIN
from custom_components.trakt_tv.models.kind import TraktKind
from custom_components.trakt_tv.models.media import Identifiers, Medias, Movie, Show
from custom_components.trakt_tv.sensor import TraktSensor

KINDS = {"movie": TraktKind.MOVIE, "show": TraktKind.SHOW}


def watchlist_item(identifier: str, title: str, listed_at: str) -> dict[str, Any]:
    release_key = "released" if identifier == "movie" else "first_aired"
    return {
        "type": identifier,
        "listed_at": listed_at,
        identifier: {
            "title": title,
            "ids": {"trakt": 1},
            release_key: "2020-01-01T00:00:00.000Z",
        },
    }


def watchlist_titles(
    identifier: str, sort_by: str, sort_order: str, max_medias: int = 20
) -> list[str]:
    """Fetch a watchlist and return the titles displayed by its sensor."""
    sensors = {
        "watchlist": {
            identifier: {
                "only_released": True,
                "only_unwatched": False,
                "max_medias": max_medias,
                "sort_by": sort_by,
                "sort_order": sort_order,
            }
        }
    }
    configuration = {"language": "en", "timezone": "UTC", "sensors": sensors}
    hass = SimpleNamespace(data={DOMAIN: {"configuration": configuration}})
    api = TraktApi.__new__(TraktApi)
    api.hass = hass
    api.get_all_pages = AsyncMock(
        return_value=[
            watchlist_item(identifier, "Beta", "2024-03-01T00:00:00.000Z"),
            watchlist_item(identifier, "alpha", "2024-02-01T00:00:00.000Z"),
            watchlist_item(identifier, "Gamma", "2024-01-01T00:00:00.000Z"),
        ]
    )

    with patch.object(Movie, "get_more_information", new=AsyncMock()), patch.object(
        Show, "get_more_information", new=AsyncMock()
    ):
        watchlist = asyncio.run(api.fetch_watchlist())

    sensor = TraktSensor(
        hass=hass,
        config_entry=SimpleNamespace(entry_id="entry"),
        coordinator=SimpleNamespace(data={"watchlist": watchlist}),
        trakt_kind=KINDS[identifier],
        source="watchlist",
        prefix="Trakt Watchlist",
        mdi_icon="mdi:movie",
    )
    assert sensor.state == len(sensor.data) - 1
    return [item["title"] for item in sensor.data[1:]]


@pytest.mark.parametrize("identifier", ["movie", "show"])
@pytest.mark.parametrize(
    "sort_by, sort_order, expected",
    [
        ("added", "asc", ["Gamma", "alpha", "Beta"]),
        ("added", "desc", ["Beta", "alpha", "Gamma"]),
        ("title", "asc", ["alpha", "Beta", "Gamma"]),
        ("title", "desc", ["Gamma", "Beta", "alpha"]),
        # None of the medias has a rating
        ("rating", "desc", ["Beta", "alpha", "Gamma"]),
    ],
)
def test_watchlist_sort(
    identifier: str, sort_by: str, sort_order: str, expected: list[str]
) -> None:
    assert watchlist_titles(identifier, sort_by, sort_order) == expected


def test_watchlist_keeps_the_first_medias_once_sorted() -> None:
    assert watchlist_titles("movie", "added", "asc", max_medias=1) == ["Gamma"]
    assert watchlist_titles("movie", "added", "desc", max_medias=1) == ["Beta"]


@pytest.mark.parametrize(
    "sort_order, expected",
    [("asc", ["Low", "High", "Unrated"]), ("desc", ["High", "Low", "Unrated"])],
)
def test_medias_without_value_are_last(sort_order: str, expected: list[str]) -> None:
    ids = Identifiers(1, None, None, None, None)
    medias = Medias(
        [
            Movie(name="Unrated", ids=ids),
            Movie(name="High", ids=ids, rating=9),
            Movie(name="Low", ids=ids, rating=2),
        ]
    )

    items = medias.sorted_items("rating", sort_order)

    assert [media.name for media in items] == expected
