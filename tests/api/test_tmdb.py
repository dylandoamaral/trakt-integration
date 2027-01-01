from freezegun import freeze_time

from custom_components.trakt_tv.api.cache import TMDB_CACHE_EXPIRATION
from custom_components.trakt_tv.const import TMDB_HOST
from custom_components.trakt_tv.sources import fetch_data

from ..fake_trakt import FakeTrakt, build_client, build_configuration, build_items


def test_tmdb_is_requested_over_https() -> None:
    assert TMDB_HOST.startswith("https://")


async def test_answers_are_cached_by_language() -> None:
    trakt = FakeTrakt()
    tmdb = build_client(trakt).tmdb

    first_answer = await tmdb.get_movie_data(1, "en")
    assert await tmdb.get_movie_data(1, "en") == first_answer
    assert trakt.tmdb.paths == ["movie/1"]

    await tmdb.get_movie_data(1, "fr")
    await tmdb.get_show_data(1, "en")
    await tmdb.get_movie_trailer(1, "en")
    assert trakt.tmdb.paths == ["movie/1", "movie/1", "tv/1", "movie/1/videos"]


async def test_errors_are_not_cached() -> None:
    trakt = FakeTrakt()
    tmdb = build_client(trakt).tmdb

    trakt.tmdb.status = 503
    assert await tmdb.get_show_trailer(1, "en") is None

    trakt.tmdb.status = 200
    assert await tmdb.get_show_trailer(1, "en") is not None


async def test_media_without_tmdb_id_is_not_requested() -> None:
    trakt = FakeTrakt()

    assert await build_client(trakt).tmdb.get_movie_data(None, "en") == {}
    assert trakt.tmdb.paths == []


async def test_refreshes_request_tmdb_once_a_day() -> None:
    trakt = FakeTrakt({"sync/collection/movies": build_items("movie", 2)})
    client = build_client(trakt)
    configuration = build_configuration({"collection": {"movie": {}}})

    with freeze_time("2026-01-02") as clock:
        await fetch_data(client, configuration)
        assert len(trakt.tmdb.paths) == 4

        clock.tick(TMDB_CACHE_EXPIRATION)
        await fetch_data(client, configuration)
        assert len(trakt.tmdb.paths) == 4

        clock.tick(1)
        await fetch_data(client, configuration)
        assert len(trakt.tmdb.paths) == 8
