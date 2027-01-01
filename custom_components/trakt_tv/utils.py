"""Helpers without any dependency on Home Assistant."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from .exception import TraktException


def split(number: int, by: int) -> list[int]:
    """Split a number in groups of a maximum size, the last one being the rest."""
    groups, rest = divmod(number, by)
    return [by] * groups + ([rest] if rest else [])


def compute_calendar_args(
    days_to_fetch: int, max_days_per_request: int
) -> list[tuple[str, int]]:
    """
    Compute the start date and the number of days of each calendar request.

    The first request starts yesterday because of timezones.
    """
    from_date = datetime.now() - timedelta(days=1)
    args = []
    for days in split(days_to_fetch, by=max_days_per_request):
        args.append((from_date.strftime("%Y-%m-%d"), days))
        from_date += timedelta(days=days)
    return args


def deserialize_json(document: str) -> Any:
    """
    Deserialize a json returning a better error than JSONDecodeError.

    :param document: The json document
    :return: The deserialized document
    """
    try:
        return json.loads(document)
    except json.decoder.JSONDecodeError as err:
        raise TraktException(
            f"Can't deserialize the following json:\n{document}"
        ) from err


def extract_value_from(data: dict[str, Any], path: list[str]) -> Any:
    """Extract a value following a path, or raise if the path is not valid."""
    value: Any = data
    try:
        for key in path:
            value = value[key]
    except KeyError as err:
        raise TraktException(
            f"Can't extract the value from the following path: {path}"
        ) from err
    return value


def parse_utc_date(date: str | None) -> datetime | None:
    """Parse an ISO date (all dates returned from Trakt) to a datetime object."""
    if not date:
        return None

    return datetime.fromisoformat(date).astimezone(UTC)
