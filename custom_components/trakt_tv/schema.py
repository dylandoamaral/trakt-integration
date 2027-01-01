"""Validation of the YAML configuration."""

import logging
from typing import Any
from zoneinfo import available_timezones

from homeassistant.helpers import config_validation as cv
from voluptuous import ALLOW_EXTRA, PREVENT_EXTRA, All, In, Required, Schema

from .const import (
    DOMAIN,
    LANGUAGE_CODES,
    NEXT_TO_WATCH_SORT_BY_OPTIONS,
    SORT_BY_OPTIONS,
    SORT_HOW_OPTIONS,
)
from .models.kind import BASIC_KINDS, NEXT_TO_WATCH_KINDS, UPCOMING_KINDS

LOGGER = logging.getLogger(__name__)


def dictionary_to_schema(
    dictionary: dict[str, Any],
    extra: int = PREVENT_EXTRA,
) -> Schema:
    """Convert nested dictionaries to a schema."""
    return Schema(
        {
            key: dictionary_to_schema(value) if isinstance(value, dict) else value
            for key, value in dictionary.items()
        },
        extra=extra,
    )


def domain_schema() -> dict[str, Any]:
    """Schema of the integration."""
    return {
        DOMAIN: {
            "sensors": sensors_schema(),
            Required("language", default="en"): In(LANGUAGE_CODES),
            Required("timezone", default="UTC"): In(available_timezones()),
        }
    }


def sensors_schema() -> dict[str, Any]:
    """Schema of the sensors, by source."""
    return {
        "upcoming": upcoming_schema(),
        "all_upcoming": upcoming_schema(),
        "next_to_watch": next_to_watch_schema(),
        "recommendation": recommendation_schema(),
        "lists": Schema([lists_schema()]),
        "anticipated": anticipated_schema(),
        "watchlist": watchlist_schema(),
        "collection": collection_schema(),
        "stats": Schema(stats_schema()),
    }


def upcoming_schema() -> dict[str, Any]:
    """Schema for the upcoming sensors."""
    subschemas = {}
    for trakt_kind in UPCOMING_KINDS:
        subschemas[trakt_kind.value.identifier] = {
            Required("days_to_fetch", default=30): cv.positive_int,
            Required("max_medias", default=3): cv.positive_int,
        }

    return subschemas


def next_to_watch_schema() -> dict[str, Any]:
    """Schema for the next to watch sensors."""
    subschemas = {}
    for trakt_kind in NEXT_TO_WATCH_KINDS:
        subschemas[trakt_kind.value.identifier] = {
            Required("max_medias", default=3): cv.positive_int,
            Required("exclude", default=[]): list,
            Required("sort_by", default="released"): In(NEXT_TO_WATCH_SORT_BY_OPTIONS),
            Required("sort_order", default="asc"): In(SORT_HOW_OPTIONS),
        }

    return subschemas


def recommendation_schema() -> dict[str, Any]:
    """Schema for the recommendation sensors."""
    subschemas = {}
    for trakt_kind in BASIC_KINDS:
        subschemas[trakt_kind.value.identifier] = {
            Required("max_medias", default=3): cv.positive_int,
        }

    return subschemas


def anticipated_schema() -> dict[str, Any]:
    """Schema for the anticipated sensors."""
    subschemas = {}
    for trakt_kind in BASIC_KINDS:
        subschemas[trakt_kind.value.identifier] = {
            Required("max_medias", default=3): cv.positive_int,
            Required("exclude_collected", default=False): cv.boolean,
        }

    return subschemas


def watchlist_schema() -> dict[str, Any]:
    """Schema for the watchlist sensor."""
    subschema = {
        Required("only_released", default=True): cv.boolean,
        Required("only_unwatched", default=True): cv.boolean,
        Required("max_medias", default=20): cv.positive_int,
        Required("sort_by", default="released"): In(
            ["released", "title", "added", "rating"]
        ),
        Required("sort_order", default="asc"): In(["asc", "desc"]),
    }

    return {
        "movie": subschema,
        "show": subschema,
    }


def collection_schema() -> dict[str, Any]:
    """Schema for the collection sensor."""
    subschema = {
        Required("max_medias", default=20): cv.positive_int,
    }

    return {
        "movie": subschema,
        "show": subschema,
    }


def replace_deprecated_sort(sort_by: Any) -> Any:
    """
    Replace the sort option rating_trakt, which does the same as rating.

    NOTE: Deprecated since 2027-01-01, remove this function from 2027-07-01.
    """
    if sort_by != "rating_trakt":
        return sort_by

    LOGGER.warning(
        "The sort option rating_trakt of the lists is deprecated and will be removed "
        "after 2027-07-01, replace it by rating which does the same"
    )
    return "rating"


def lists_schema() -> dict[Required, Any]:
    """Schema for a list sensor."""
    return {
        Required("list_id"): cv.string,
        Required("friendly_name"): cv.string,
        Required("max_medias", default=3): cv.positive_int,
        Required("private_list", default=False): cv.boolean,
        Required("media_type", default=""): cv.string,
        Required("sort_by", default="rank"): All(
            replace_deprecated_sort, In(SORT_BY_OPTIONS)
        ),
        Required("sort_order", default="asc"): In(SORT_HOW_OPTIONS),
    }


def stats_schema() -> list[str]:
    """Stats that can be enabled."""
    return [
        "all",
        "movies_plays",
        "movies_watched",
        "movies_minutes",
        "movies_collected",
        "movies_ratings",
        "movies_comments",
        "shows_watched",
        "shows_collected",
        "shows_ratings",
        "shows_comments",
        "seasons_ratings",
        "seasons_comments",
        "episodes_plays",
        "episodes_watched",
        "episodes_minutes",
        "episodes_collected",
        "episodes_ratings",
        "episodes_comments",
        "network_friends",
        "network_followers",
        "network_following",
        "ratings_total",
    ]


configuration_schema = dictionary_to_schema(domain_schema(), extra=ALLOW_EXTRA)
