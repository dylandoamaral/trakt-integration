from freezegun import freeze_time

from custom_components.trakt_tv.api.cache import (
    LONG_CACHE_EXPIRATION,
    TMDB_CACHE_EXPIRATION,
    Cache,
)


def test_retrieve_until_expiration() -> None:
    cache = Cache()

    with freeze_time("2026-01-02") as clock:
        cache.insert("key", 10)
        clock.tick(480)
        assert cache.retrieve("key") == 10

        clock.tick(1)
        assert cache.retrieve("key") is None
        assert len(cache) == 0


def test_retrieve_with_a_longer_expiration() -> None:
    cache = Cache()

    with freeze_time("2026-01-02") as clock:
        cache.insert("key", 10)
        clock.tick(3000)
        assert cache.retrieve("key", LONG_CACHE_EXPIRATION) == 10


def test_retrieve_missing() -> None:
    assert Cache().retrieve("key") is None


def test_prune_removes_only_old_values() -> None:
    cache = Cache()

    with freeze_time("2026-01-02") as clock:
        cache.insert("old", 1)
        clock.tick(3601)
        cache.insert("recent", 2)
        cache.prune()

        assert len(cache) == 1
        assert cache.retrieve("recent") == 2


def test_prune_keeps_the_values_of_a_longer_expiration() -> None:
    cache = Cache()

    with freeze_time("2026-01-02") as clock:
        cache.insert("key", 1)
        clock.tick(TMDB_CACHE_EXPIRATION)
        cache.prune(TMDB_CACHE_EXPIRATION)
        assert len(cache) == 1

        clock.tick(1)
        cache.prune(TMDB_CACHE_EXPIRATION)
        assert len(cache) == 0
