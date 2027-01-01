from typing import Any

import pytest
import voluptuous as vol

from custom_components.trakt_tv.const import DOMAIN
from custom_components.trakt_tv.schema import (
    collection_schema,
    configuration_schema,
    dictionary_to_schema,
)

from .fake_trakt import build_configuration


def test_dictionary_to_schema() -> None:
    schema = dictionary_to_schema({"name": str})

    assert schema({"name": "john"}) == {"name": "john"}


def test_default_options() -> None:
    configuration = build_configuration(
        {"upcoming": {"movie": {}}, "watchlist": {"movie": {}}}
    )

    assert configuration.language == "en"
    assert configuration.get_options("upcoming") == {
        "movie": {"days_to_fetch": 30, "max_medias": 3}
    }
    assert configuration.get_options("watchlist") == {
        "movie": {
            "max_medias": 20,
            "only_released": True,
            "only_unwatched": True,
            "sort_by": "released",
            "sort_order": "asc",
        }
    }


def test_upcoming_rejects_the_kinds_of_other_sources() -> None:
    sensors: dict[str, Any] = {"upcoming": {"only_aired": {}}}

    with pytest.raises(vol.MultipleInvalid):
        configuration_schema({DOMAIN: {"timezone": "UTC", "sensors": sensors}})


def test_collection_schema_defaults() -> None:
    configuration = dictionary_to_schema(collection_schema())({"movie": {}})

    assert configuration["movie"]["max_medias"] == 20


@pytest.mark.parametrize(
    "option", ["sort_by", "sort_order", "only_released", "only_unwatched"]
)
def test_collection_schema_rejects_watchlist_options(option: str) -> None:
    schema = dictionary_to_schema(collection_schema())

    with pytest.raises(vol.MultipleInvalid):
        schema({"movie": {option: True}})
