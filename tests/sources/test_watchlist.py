from typing import Any

import pytest

from custom_components.trakt_tv.api.tmdb import TmdbClient
from custom_components.trakt_tv.models.media import Media, Movie, Show
from custom_components.trakt_tv.sources.watchlist import fetch_watchlist

from ..fake_trakt import (
    FakeTrakt,
    build_client,
    build_configuration,
    build_items,
    build_media,
)


def watchlist_item(identifier: str, title: str, listed_at: str) -> dict[str, Any]:
    release_key = "released" if identifier == "movie" else "first_aired"
    media = build_media(1, title=title, **{release_key: "2020-01-01T00:00:00.000Z"})
    return {"type": identifier, "listed_at": listed_at, identifier: media}


async def watchlist_titles(
    identifier: str, sort_by: str, sort_order: str, max_medias: int = 20
) -> list[str]:
    """Fetch a watchlist and return its titles."""
    options = {
        "only_unwatched": False,
        "max_medias": max_medias,
        "sort_by": sort_by,
        "sort_order": sort_order,
    }
    api_sort_by = "released" if sort_by == "rating" else sort_by
    trakt = FakeTrakt(
        {
            f"users/me/watchlist/{identifier}s/{api_sort_by}": [
                watchlist_item(identifier, "Beta", "2024-03-01T00:00:00.000Z"),
                watchlist_item(identifier, "alpha", "2024-02-01T00:00:00.000Z"),
                watchlist_item(identifier, "Gamma", "2024-01-01T00:00:00.000Z"),
            ]
        }
    )
    watchlist = await fetch_watchlist(
        build_client(trakt), build_configuration({"watchlist": {identifier: options}})
    )
    return [media.name for media in watchlist[identifier]]


@pytest.mark.parametrize("identifier", ["movie", "show"])
@pytest.mark.parametrize(
    ("sort_by", "sort_order", "expected"),
    [
        ("added", "asc", ["Gamma", "alpha", "Beta"]),
        ("added", "desc", ["Beta", "alpha", "Gamma"]),
        ("title", "asc", ["alpha", "Beta", "Gamma"]),
        ("title", "desc", ["Gamma", "Beta", "alpha"]),
        # None of the medias has a rating
        ("rating", "desc", ["Beta", "alpha", "Gamma"]),
    ],
)
async def test_watchlist_sort(
    identifier: str, sort_by: str, sort_order: str, expected: list[str]
) -> None:
    assert await watchlist_titles(identifier, sort_by, sort_order) == expected


async def test_watchlist_keeps_the_first_medias_once_sorted() -> None:
    assert await watchlist_titles("movie", "added", "asc", max_medias=1) == ["Gamma"]
    assert await watchlist_titles("movie", "added", "desc", max_medias=1) == ["Beta"]


@pytest.fixture
def completed_ids(monkeypatch: pytest.MonkeyPatch) -> list[int | None]:
    """Rate the medias on TMDB, and return the ids of the completed ones."""
    ratings = {1: 5.0, 2: 9.0, 3: None, 4: 7.0}
    ids: list[int | None] = []

    async def get_more_information(
        media: Media, tmdb: TmdbClient, language: str
    ) -> None:
        ids.append(media.ids.tmdb)
        media.rating = ratings[media.ids.tmdb or 0]

    for model in (Movie, Show):
        monkeypatch.setattr(model, "get_more_information", get_more_information)
    return ids


async def watchlist_ids(identifier: str, **options: Any) -> list[int | None]:
    """Fetch two medias of a watchlist of four, and return their ids."""
    items = build_items(identifier, 4)
    trakt = FakeTrakt({f"users/me/watchlist/{identifier}s/released": items})
    options = {
        "only_released": False,
        "only_unwatched": False,
        "max_medias": 2,
        **options,
    }
    watchlist = await fetch_watchlist(
        build_client(trakt), build_configuration({"watchlist": {identifier: options}})
    )
    return [media.ids.trakt for media in watchlist[identifier]]


@pytest.mark.parametrize("identifier", ["movie", "show"])
@pytest.mark.parametrize(
    ("sort_order", "expected"), [("desc", [2, 4]), ("asc", [1, 4])]
)
async def test_sort_by_rating_selects_among_the_whole_watchlist(
    completed_ids: list[int | None],
    identifier: str,
    sort_order: str,
    expected: list[int],
) -> None:
    ids = await watchlist_ids(identifier, sort_by="rating", sort_order=sort_order)

    assert ids == expected
    assert sorted(completed_ids, key=str) == [1, 2, 3, 4]


async def test_other_sorts_only_complete_the_displayed_medias(
    completed_ids: list[int | None],
) -> None:
    assert await watchlist_ids("movie", sort_by="released") == [1, 2]
    assert completed_ids == [1, 2]


async def test_only_unwatched_uses_every_page() -> None:
    options = {"only_released": False, "max_medias": 500}
    answers = {}
    for identifier in ("movie", "show"):
        items = build_items(identifier, 600)
        answers[f"users/me/watchlist/{identifier}s/released"] = items
        answers[f"sync/watched/{identifier}s"] = items[:280]
        answers[f"sync/collection/{identifier}s"] = items[280:560]

    watchlist = await fetch_watchlist(
        build_client(FakeTrakt(answers)),
        build_configuration({"watchlist": {"movie": options, "show": options}}),
    )

    for identifier in ("movie", "show"):
        ids = {media.ids.trakt for media in watchlist[identifier]}
        assert ids == set(range(561, 601))


async def test_only_released_hides_upcoming_and_undated_medias() -> None:
    trakt = FakeTrakt(
        {
            "users/me/watchlist/movies/released": [
                {"movie": build_media(1, released="2020-01-01")},
                {"movie": build_media(2, released="2999-01-01")},
                {"movie": build_media(3)},
            ]
        }
    )
    configuration = build_configuration({"watchlist": {"movie": {}}})

    watchlist = await fetch_watchlist(build_client(trakt), configuration)

    assert [media.ids.trakt for media in watchlist["movie"]] == [1]
