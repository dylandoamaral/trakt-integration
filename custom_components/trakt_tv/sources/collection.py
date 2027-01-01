"""Medias collected by the user."""

from typing import Any

from ..api.client import TraktClient
from ..configuration import Configuration
from ..models.kind import BASIC_KINDS
from ..models.media import Media, complete_medias

MAX_PAGE_SIZE = 100


async def fetch_collection(
    client: TraktClient, configuration: Configuration
) -> dict[str, list[Media]]:
    """Fetch the collection of each configured kind."""
    options = configuration.get_options("collection")
    res = {}

    for kind in BASIC_KINDS:
        identifier = kind.value.identifier
        if identifier not in options:
            continue

        raw_medias = await _fetch_first_medias(
            client,
            f"sync/collection/{kind.value.path}?extended=full",
            options[identifier]["max_medias"],
        )
        medias = [
            kind.value.model.from_trakt(media[identifier]) for media in raw_medias
        ]
        await complete_medias(medias, client.tmdb, configuration.language)
        res[identifier] = medias

    return res


async def _fetch_first_medias(
    client: TraktClient, url: str, max_medias: int
) -> list[dict[str, Any]]:
    """Fetch only the pages needed to get the first medias."""
    medias: list[dict[str, Any]] = []
    page = 1

    while len(medias) < max_medias:
        limit = min(MAX_PAGE_SIZE, max_medias - len(medias))
        page_medias = await client.request("get", f"{url}&page={page}&limit={limit}")
        medias.extend((page_medias or [])[:limit])

        if not page_medias or len(page_medias) < limit:
            break
        page += 1

    return medias
