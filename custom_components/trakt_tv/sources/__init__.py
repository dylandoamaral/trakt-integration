"""
Sources of the sensors.

Each module fetches the medias of one section of the configuration. Its function takes
the options of the configured sensors, and returns the medias of each of them.
"""

from asyncio import gather
from collections.abc import Awaitable, Callable
from typing import Any

from ..api.cache import TMDB_CACHE_EXPIRATION
from ..api.client import TraktClient
from ..configuration import Configuration
from ..data import TraktData
from ..models.media import Media
from .anticipated import fetch_anticipated
from .calendar import fetch_all_upcoming, fetch_upcoming
from .collection import fetch_collection
from .lists import fetch_lists
from .next_to_watch import fetch_next_to_watch
from .recommendation import fetch_recommendation
from .stats import fetch_stats
from .watchlist import fetch_watchlist

type FetchMedias = Callable[
    [TraktClient, Configuration], Awaitable[dict[str, list[Media]]]
]

MEDIA_SOURCES: dict[str, FetchMedias] = {
    "upcoming": fetch_upcoming,
    "all_upcoming": fetch_all_upcoming,
    "recommendation": fetch_recommendation,
    "anticipated": fetch_anticipated,
    "watchlist": fetch_watchlist,
    "collection": fetch_collection,
    "next_to_watch": fetch_next_to_watch,
    "lists": fetch_lists,
}


async def fetch_data(client: TraktClient, configuration: Configuration) -> TraktData:
    """Fetch the data of every configured sensor."""
    # Refresh the token before starting the parallel requests, otherwise each of them
    # would retry a failing refresh.
    await client.async_get_access_token()

    async def fetch_configured_stats() -> dict[str, Any]:
        if not configuration.source_exists("stats"):
            return {}
        return await fetch_stats(client)

    sources = [name for name in MEDIA_SOURCES if configuration.source_exists(name)]
    stats, *medias = await gather(
        fetch_configured_stats(),
        *(MEDIA_SOURCES[source](client, configuration) for source in sources),
    )
    client.cache.prune()
    client.tmdb.cache.prune(TMDB_CACHE_EXPIRATION)

    return TraktData(medias=dict(zip(sources, medias, strict=True)), stats=stats)
