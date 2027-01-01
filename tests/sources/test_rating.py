from typing import Any

import pytest
from freezegun import freeze_time

from custom_components.trakt_tv.sources import fetch_data

from ..fake_trakt import FakeTrakt, build_client, build_configuration, build_media

SHOW = build_media(1, rating=7.5)
AIRED_LATER = {"first_aired": "2026-01-12T00:00:00.000Z", "show": SHOW}


@freeze_time("2026-01-10")
@pytest.mark.parametrize(
    ("source", "identifier", "options", "path", "answer"),
    [
        ("upcoming", "show", {}, "calendars/my/shows/2026-01-09/30", AIRED_LATER),
        ("all_upcoming", "show", {}, "calendars/all/shows/2026-01-09/30", AIRED_LATER),
        ("recommendation", "show", {}, "recommendations/shows", SHOW),
        ("anticipated", "show", {}, "shows/anticipated", {"show": SHOW}),
        ("collection", "show", {}, "sync/collection/shows", {"show": SHOW}),
        ("next_to_watch", "all", {}, "sync/watched/shows", {"show": SHOW}),
        (
            "watchlist",
            "show",
            {"only_released": False},
            "users/me/watchlist/shows/released",
            {"show": SHOW},
        ),
    ],
)
async def test_every_source_displays_the_rating_of_trakt(
    source: str,
    identifier: str,
    options: dict[str, Any],
    path: str,
    answer: dict[str, Any],
) -> None:
    trakt = FakeTrakt(
        {
            path: [answer],
            "shows/1/progress/watched": {
                "aired": 2,
                "completed": 1,
                "next_episode": {"season": 1, "number": 2},
            },
            "shows/1/seasons/1/episodes/2": {
                "season": 1,
                "number": 2,
                "title": "Episode",
                "ids": {},
                "first_aired": "2026-01-01T00:00:00.000Z",
            },
        }
    )
    trakt.tmdb.answers["tv/1"] = {"vote_average": 2.0}

    data = await fetch_data(
        build_client(trakt), build_configuration({source: {identifier: options}})
    )

    medias = data.medias[source][identifier]
    assert [media.to_homeassistant()["rating"] for media in medias] == [7.5]
    # Trakt only returns the rating with the full information
    url = next(url for url in trakt.urls if url.startswith(path) and "extended=" in url)
    assert "extended=full" in url
