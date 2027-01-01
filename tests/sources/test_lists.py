from typing import Any

import pytest

from custom_components.trakt_tv.sources.lists import fetch_lists, get_list_path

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
    options = {"list_id": "watchlist", "friendly_name": "Mine", "private_list": True}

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
