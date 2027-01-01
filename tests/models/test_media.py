import time
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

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
TMDB_IDS = Identifiers(1, None, None, None, 1)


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


@pytest.mark.parametrize("model", [Movie, Show])
async def test_media_without_vote_has_no_rating(model: type[Media]) -> None:
    media = model.from_trakt(build_media(1, rating=0.0))
    trakt = FakeTrakt()
    for path in ("movie/1", "tv/1"):
        trakt.tmdb.answers[path] = {"vote_average": 8.0}

    await media.get_more_information(build_client(trakt).tmdb, "en")

    assert "rating" not in media.to_homeassistant()


async def test_movie_is_completed_by_tmdb() -> None:
    movie = Movie.from_trakt(build_media(1, rating=7.53412))

    await movie.get_more_information(build_client(FakeTrakt()).tmdb, "en")

    assert movie.to_homeassistant() == {
        "title": "Title 1",
        "poster": "https://image.tmdb.org/t/p/w500/poster",
        "fanart": "https://image.tmdb.org/t/p/w500/fanart",
        "genres": ["Drama"],
        "rating": 7.5,
        "rating_trakt": 7.53412,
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
    ("model", "path", "answer"),
    [
        (Movie, "movie/1", {"title": "Titre"}),
        # TMDB names the title of the shows differently
        (Show, "tv/1", {"name": "Titre"}),
    ],
)
async def test_title_is_translated_by_tmdb(
    model: type[Media], path: str, answer: dict[str, Any]
) -> None:
    media = model.from_trakt(build_media(1))
    trakt = FakeTrakt()
    trakt.tmdb.answers[path] = answer

    await media.get_more_information(build_client(trakt).tmdb, "fr")

    assert media.to_homeassistant()["title"] == "Titre"


async def test_title_of_trakt_is_kept_without_tmdb_title() -> None:
    show = Show.from_trakt(build_media(1))

    await show.get_more_information(build_client(FakeTrakt()).tmdb, "fr")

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


@pytest.fixture(params=["UTC", "America/New_York", "Europe/Paris"])
def machine_timezone(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Change the timezone of the machine."""
    with monkeypatch.context() as context:
        context.setenv("TZ", request.param)
        time.tzset()
        yield
    time.tzset()


@pytest.mark.usefixtures("machine_timezone")
async def test_release_dates_of_tmdb_are_comparable() -> None:
    tmdb = build_client(FakeTrakt()).tmdb
    movie = Movie(name="Movie", ids=TMDB_IDS)
    show = Show(name="Show", ids=TMDB_IDS)
    later_show = Show(
        name="Later show", ids=TMDB_IDS, released=datetime(2026, 1, 1, tzinfo=UTC)
    )
    medias: list[Media] = [later_show, show, movie]

    for media in medias:
        await media.get_more_information(tmdb, "en")

    # TMDB gives the same day for both, which has to be the same instant
    assert movie.released is not None
    assert movie.released.year >= 2019
    assert movie.released == show.released
    assert sort_medias(medias, "released")[-1] is later_show


@pytest.mark.usefixtures("machine_timezone")
async def test_medias_without_release_date_are_comparable() -> None:
    dated = Movie(name="Dated", ids=IDS, released=datetime(2026, 1, 1, tzinfo=UTC))
    undated: list[Media] = [
        Movie(name="Movie", ids=TMDB_IDS),
        Show(name="Show", ids=TMDB_IDS),
    ]
    trakt = FakeTrakt()
    trakt.tmdb.answers = {
        "movie/1": {"release_date": ""},
        "tv/1": {"first_air_date": None},
    }

    for media in undated:
        await media.get_more_information(build_client(trakt).tmdb, "en")

    assert sort_medias([dated, *undated], "released") == [*undated, dated]
    for media in undated:
        assert media.to_homeassistant()["airdate"] == "0001-01-01T00:00:00Z"
