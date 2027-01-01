"""Medias that the user wants to watch."""

from datetime import datetime
from typing import Any

from ..api.client import TraktClient
from ..configuration import Configuration
from ..models.kind import BASIC_KINDS, TraktKind
from ..models.media import Media, complete_medias, sort_medias

# Without the seasons, the answer is much smaller for the shows
WATCHED_PATHS = {
    TraktKind.MOVIE: "sync/watched/movies",
    TraktKind.SHOW: "sync/watched/shows?extended=noseasons",
}


async def fetch_watchlist(
    client: TraktClient, configuration: Configuration
) -> dict[str, list[Media]]:
    """Fetch the watchlist of each configured kind."""
    options = configuration.get_options("watchlist")
    return {
        kind.value.identifier: await _fetch_kind(
            client, configuration, kind, options[kind.value.identifier]
        )
        for kind in BASIC_KINDS
        if kind.value.identifier in options
    }


async def _fetch_kind(
    client: TraktClient,
    configuration: Configuration,
    kind: TraktKind,
    options: dict[str, Any],
) -> list[Media]:
    """Fetch the watchlist of a kind, filtered and sorted as asked by the user."""
    identifier = kind.value.identifier
    sort_by = options["sort_by"]
    # The API does not support sorting by rating, so we handle it manually later
    api_sort_by = sort_by if sort_by != "rating" else "released"

    raw_medias = await client.get_all_pages(
        f"users/me/watchlist/{kind.value.path}/{api_sort_by}?extended=full"
    )
    medias = [
        kind.value.model.from_trakt(
            {**media[identifier], "listed_at": media.get("listed_at")}
        )
        for media in raw_medias
    ]

    if options["only_unwatched"]:
        seen_ids = await _fetch_seen_ids(client, kind)
        medias = [media for media in medias if media.ids.trakt not in seen_ids]

    if options["only_released"]:
        now = datetime.now(configuration.timezone)
        medias = [media for media in medias if media.released and media.released <= now]

    # The rating comes from TMDB, so every media is needed to find the best rated ones.
    # Otherwise, only complete the displayed medias to send fewer requests.
    is_sorted_by_rating = sort_by == "rating"
    if is_sorted_by_rating:
        await complete_medias(medias, client.tmdb, configuration.language)

    # Sort before slicing to keep the medias that come first for the user
    medias = sort_medias(medias, sort_by, options["sort_order"])[
        : options["max_medias"]
    ]

    if not is_sorted_by_rating:
        await complete_medias(medias, client.tmdb, configuration.language)
    return medias


async def _fetch_seen_ids(client: TraktClient, kind: TraktKind) -> set[int]:
    """Fetch the trakt ids of the medias already watched or collected."""
    identifier = kind.value.identifier
    watched = await client.get_all_pages(WATCHED_PATHS[kind])
    collected = await client.get_all_pages(f"sync/collection/{kind.value.path}")
    return {media[identifier]["ids"]["trakt"] for media in [*watched, *collected]}
