from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.trakt_tv.models.media import (
    Identifiers,
    Media,
    Movie,
    Show,
    sort_medias,
)

from ..fake_trakt import FakeTrakt, build_client, build_media

IDS = Identifiers(1, None, None, None, None)


@pytest.mark.parametrize(
    ("sort_order", "expected"),
    [("asc", ["Low", "High", "Unrated"]), ("desc", ["High", "Low", "Unrated"])],
)
def test_medias_without_value_are_last(sort_order: str, expected: list[str]) -> None:
    medias = [
        Movie(name="Unrated", ids=IDS),
        Movie(name="High", ids=IDS, rating=9),
        Movie(name="Low", ids=IDS, rating=2),
    ]

    assert [m.name for m in sort_medias(medias, "rating", sort_order)] == expected


async def test_movie_is_completed_by_tmdb() -> None:
    movie = Movie.from_trakt(build_media(1, rating=7.5))

    await movie.get_more_information(build_client(FakeTrakt()).tmdb, "en")

    assert movie.to_homeassistant() == {
        "title": "Title 1",
        "poster": "https://image.tmdb.org/t/p/w500/poster",
        "fanart": "https://image.tmdb.org/t/p/w500/fanart",
        "genres": ["Drama"],
        "rating_trakt": 7.5,
        "runtime": None,
        "summary": "Summary",
        "trailer": "https://www.youtube.com/watch?v=trailer",
        "release": "$day, $date $time",
        "airdate": movie_airdate(movie),
        "deep_link": "https://trakt.tv/movies/slug-1",
        "ids": {
            "trakt": 1,
            "slug": "slug-1",
            "tvdb": None,
            "imdb": None,
            "tmdb": 1,
        },
    }


@pytest.mark.parametrize(
    ("model", "function", "answer"),
    [
        (Movie, "get_movie_data", {"title": "Titre"}),
        # TMDB names the title of the shows differently
        (Show, "get_show_data", {"name": "Titre"}),
    ],
)
async def test_title_is_translated_by_tmdb(
    model: type[Media], function: str, answer: dict[str, Any]
) -> None:
    media = model.from_trakt(build_media(1))

    with patch(
        f"custom_components.trakt_tv.models.media.{function}",
        AsyncMock(return_value=answer),
    ) as get_data:
        await media.get_more_information("fr")

    get_data.assert_awaited_once_with(1, "fr")
    assert media.to_homeassistant()["title"] == "Titre"


async def test_title_of_trakt_is_kept_without_tmdb_title() -> None:
    show = Show.from_trakt(build_media(1))

    await show.get_more_information("fr")

    assert show.to_homeassistant()["title"] == "Title 1"


def movie_airdate(movie: Movie) -> str:
    assert movie.released is not None
    return movie.released.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_show_displays_its_episode() -> None:
    episode = {"season": 1, "number": 12, "title": "Finale", "ids": {"trakt": 2}}
    show = Show.from_trakt(
        {
            "show": build_media(1),
            "episode": episode,
            "first_aired": "2026-01-01T10:00:00.000Z",
        }
    )

    information = show.to_homeassistant()

    assert show.released == datetime(2026, 1, 1, 10, tzinfo=UTC)
    assert information["airdate"] == "2026-01-01T10:00:00Z"
    assert information["episode"] == "Finale"
    assert information["number"] == "S01E12"
    assert (
        information["deep_link"]
        == "https://trakt.tv/shows/slug-1/seasons/01/episodes/12"
    )
