"""Medias of the lists created by the user or by someone else."""

import logging
from asyncio import gather
from typing import Any

from ..api.client import TraktClient
from ..configuration import Configuration
from ..models.media import MODELS, Media, complete_medias, sort_medias

LOGGER = logging.getLogger(__name__)

# Lists that exist for every user, with their own path in the API
BUILT_IN_LISTS = ["watchlist", "favorites"]

# Sort options relying on values that TMDB can change or provide
TMDB_SORT_OPTIONS = ["rating", "runtime", "released"]


async def fetch_lists(
    client: TraktClient, configuration: Configuration
) -> dict[str, list[Media]]:
    """Fetch each configured list, by friendly name."""
    lists = configuration.get_options("lists")
    medias = await gather(
        *(_fetch_list(client, configuration, options) for options in lists.values())
    )
    return {
        name: list_medias
        for name, list_medias in zip(lists, medias, strict=True)
        if list_medias
    }


def get_list_path(options: dict[str, Any]) -> str | None:
    """Return the path of a list, or None if the list is not supported."""
    list_id = options["list_id"]
    media_type = options["media_type"]

    if options["private_list"]:
        path = (
            f"users/me/{list_id}"
            if list_id in BUILT_IN_LISTS
            else f"users/me/lists/{list_id}/items"
        )
    elif list_id.isnumeric():
        path = f"lists/{list_id}/items"
    else:
        LOGGER.warning(
            "Public lists only support numeric list_id, %s is not valid", list_id
        )
        return None

    if not media_type:
        return path
    if media_type not in MODELS:
        LOGGER.warning("Filtering list on %s is not supported", media_type)
        return None
    return f"{path}/{media_type}"


async def _fetch_list(
    client: TraktClient, configuration: Configuration, options: dict[str, Any]
) -> list[Media]:
    """Fetch the medias of a list."""
    path = get_list_path(options)
    if path is None:
        return []

    # The extended information is used for sorting
    raw_medias = await client.get_all_pages(f"{path}?extended=full")

    medias: list[Media] = []
    for media in raw_medias:
        media_type = media.get("type")
        if model := MODELS.get(media_type):
            medias.append(model.from_trakt(media))
        else:
            LOGGER.warning(
                "Media type %s in %s is not supported",
                media_type,
                options["friendly_name"],
            )

    if not medias:
        LOGGER.warning("No entries found for list %s", options["friendly_name"])

    # Avoid requesting TMDB for medias that are not displayed, when the order is known
    if options["sort_by"] not in TMDB_SORT_OPTIONS:
        medias = sort_medias(medias, options["sort_by"], options["sort_order"])[
            : options["max_medias"]
        ]

    await complete_medias(medias, client.tmdb, configuration.language)
    return medias
