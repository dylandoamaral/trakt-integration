import time
from collections.abc import Iterator
from typing import Any

import pytest
import voluptuous as vol

from custom_components.trakt_tv.const import DOMAIN
from custom_components.trakt_tv.schema import (
    collection_schema,
    configuration_schema,
    dictionary_to_schema,
    domain_schema,
)

from .fake_trakt import build_configuration


@pytest.fixture
def summer_time(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Use a local timezone whose abbreviation is not a TZ identifier."""
    with monkeypatch.context() as patch:
        patch.setenv("TZ", "CEST-2")
        time.tzset()
        yield
    time.tzset()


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


@pytest.mark.usefixtures("summer_time")
def test_default_timezone_is_utc_whatever_the_local_timezone() -> None:
    schema = dictionary_to_schema(domain_schema())

    assert schema({DOMAIN: {}})[DOMAIN]["timezone"] == "UTC"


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


@pytest.mark.parametrize(
    ("sort_by", "is_deprecated"), [("rating_trakt", True), ("rating", False)]
)
def test_deprecated_sort_of_the_lists_is_replaced(
    sort_by: str, is_deprecated: bool, caplog: pytest.LogCaptureFixture
) -> None:
    options = {"list_id": "1", "friendly_name": "List", "sort_by": sort_by}

    lists = build_configuration({"lists": [options]}).get_options("lists")

    assert lists["List"]["sort_by"] == "rating"
    assert ("rating_trakt of the lists is deprecated" in caplog.text) == is_deprecated


def test_unknown_sort_of_the_lists_is_rejected() -> None:
    options = {"list_id": "1", "friendly_name": "List", "sort_by": "unknown"}

    with pytest.raises(vol.MultipleInvalid):
        build_configuration({"lists": [options]})
