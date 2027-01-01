from typing import Any

import pytest
from homeassistant.core import HomeAssistant

from custom_components.trakt_tv.sources.lists import fetch_lists, get_list_path

from ..conftest import SetupAccount
from ..fake_trakt import (
    FakeTrakt,
    build_client,
    build_configuration,
    build_items,
    build_media,
)


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({"list_id": "12"}, "lists/12/items"),
        ({"list_id": "12", "media_type": "movie"}, "lists/12/items/movie"),
        ({"list_id": "12", "media_type": "person"}, None),
        ({"list_id": "name"}, None),
        ({"list_id": "name", "private_list": True}, "users/me/lists/name/items"),
        ({"list_id": "watchlist", "private_list": True}, "users/me/watchlist"),
        (
            {"list_id": "favorites", "private_list": True, "media_type": "show"},
            "users/me/favorites/show",
        ),
    ],
)
def test_list_path(options: dict[str, Any], expected: str | None) -> None:
    sensors = {"lists": [{"friendly_name": "List", **options}]}
    lists = build_configuration(sensors).get_options("lists")

    assert get_list_path(lists["List"]) == expected


async def test_list_uses_every_page() -> None:
    trakt = FakeTrakt({"users/me/watchlist": build_items("movie", 280)})
    options = {
        "list_id": "watchlist",
        "friendly_name": "Mine",
        "private_list": True,
        "max_medias": 280,
    }

    lists = await fetch_lists(
        build_client(trakt), build_configuration({"lists": [options]})
    )

    assert [media.ids.trakt for media in lists["Mine"]] == list(range(1, 281))


async def test_unsupported_items_and_empty_lists_are_skipped() -> None:
    trakt = FakeTrakt(
        {
            "lists/1/items": [
                {"type": "person", "person": {}},
                {"type": "show", "show": build_media(1)},
            ]
        }
    )
    sensors = {
        "lists": [
            {"list_id": "1", "friendly_name": "Mixed"},
            {"list_id": "2", "friendly_name": "Empty"},
        ]
    }

    lists = await fetch_lists(build_client(trakt), build_configuration(sensors))

    assert list(lists) == ["Mixed"]
    assert [media.ids.trakt for media in lists["Mixed"]] == [1]


@pytest.mark.parametrize(
    ("sort_by", "sort_order", "expected"),
    [
        ("rank", "asc", [1, 2]),
        ("rank", "desc", [5, 4]),
        ("rating_trakt", "desc", [3, 1]),
        ("listed_at", "asc", [5, 4]),
    ],
)
async def test_tmdb_is_only_requested_for_displayed_medias(
    sort_by: str, sort_order: str, expected: list[int]
) -> None:
    ratings = {1: 8, 2: 5, 3: 9, 4: 6, 5: 7}
    items = [
        {
            "type": "movie",
            "rank": trakt_id,
            "listed_at": f"2026-01-0{9 - trakt_id}T00:00:00.000Z",
            "movie": build_media(trakt_id, rating=rating),
        }
        for trakt_id, rating in ratings.items()
    ]
    trakt = FakeTrakt({"lists/1/items": items})
    options = {
        "list_id": "1",
        "friendly_name": "List",
        "max_medias": 2,
        "sort_by": sort_by,
        "sort_order": sort_order,
    }

    lists = await fetch_lists(
        build_client(trakt), build_configuration({"lists": [options]})
    )

    assert [media.ids.trakt for media in lists["List"]] == expected
    assert sorted(trakt.tmdb.paths) == sorted(
        path for id_ in expected for path in (f"movie/{id_}", f"movie/{id_}/videos")
    )


@pytest.mark.parametrize(
    ("sort_by", "tmdb_key", "values"),
    [
        ("rating", "vote_average", [5, 7, 9]),
        ("runtime", "runtime", [90, 100, 120]),
        ("released", "release_date", ["2020-01-01", "2021-01-01", "2022-01-01"]),
    ],
)
async def test_sensor_displays_the_first_medias_according_to_tmdb(
    hass: HomeAssistant,
    trakt: FakeTrakt,
    setup_account: SetupAccount,
    sort_by: str,
    tmdb_key: str,
    values: list[Any],
) -> None:
    trakt.answers["lists/1/items"] = build_items("movie", 3)
    for trakt_id, value in enumerate(values, start=1):
        trakt.tmdb.answers[f"movie/{trakt_id}"] = {tmdb_key: value}

    await setup_account(
        {
            "lists": [
                {
                    "list_id": "1",
                    "friendly_name": "List",
                    "max_medias": 1,
                    "sort_by": sort_by,
                    "sort_order": "desc",
                }
            ]
        }
    )

    state = hass.states.get("sensor.trakt_list_list")
    assert state is not None
    assert [media["title"] for media in state.attributes["data"][1:]] == ["Title 3"]
