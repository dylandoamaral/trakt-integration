import pytest
from freezegun import freeze_time

from custom_components.trakt_tv.exception import TraktException
from custom_components.trakt_tv.utils import (
    compute_calendar_args,
    deserialize_json,
    extract_value_from,
    split,
)


@pytest.mark.parametrize(
    ("number", "by", "expected"),
    [
        (10, 3, [3, 3, 3, 1]),
        (1, 3, [1]),
        (3, 3, [3]),
        (9, 3, [3, 3, 3]),
        (90, 33, [33, 33, 24]),
    ],
)
def test_split(number: int, by: int, expected: list[int]) -> None:
    assert split(number, by) == expected


@freeze_time("2022-03-13")
def test_compute_calendar_args() -> None:
    assert compute_calendar_args(90, 33) == [
        ("2022-03-12", 33),
        ("2022-04-14", 33),
        ("2022-05-17", 24),
    ]


def test_deserialize_json() -> None:
    assert deserialize_json('{"name":"Trakt"}') == {"name": "Trakt"}


def test_deserialize_invalid_json() -> None:
    with pytest.raises(TraktException):
        deserialize_json('{"name":"}')


def test_extract_value_from() -> None:
    assert extract_value_from({"show": {"id": 1}}, ["show", "id"]) == 1
    with pytest.raises(TraktException):
        extract_value_from({"show": {}}, ["show", "id"])
