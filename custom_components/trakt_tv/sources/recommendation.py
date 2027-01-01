"""Medias recommended by Trakt to the user."""

from asyncio import gather

from ..api.client import TraktClient
from ..configuration import Configuration
from ..models.kind import BASIC_KINDS, TraktKind
from ..models.media import Media, complete_medias


async def fetch_recommendation(
    client: TraktClient, configuration: Configuration
) -> dict[str, list[Media]]:
    """Fetch the recommendations of each configured kind."""
    options = configuration.get_options("recommendation")
    kinds = [kind for kind in BASIC_KINDS if kind.value.identifier in options]

    async def fetch_kind(kind: TraktKind) -> list[Media]:
        max_medias = options[kind.value.identifier]["max_medias"]
        raw_medias = await client.request(
            "get",
            f"recommendations/{kind.value.path}"
            f"?limit={max_medias}&ignore_collected=false&extended=full",
        )
        medias = [kind.value.model.from_trakt(media) for media in raw_medias or []]
        await complete_medias(medias, client.tmdb, configuration.language)
        return medias

    medias = await gather(*(fetch_kind(kind) for kind in kinds))
    return {
        kind.value.identifier: kind_medias
        for kind, kind_medias in zip(kinds, medias, strict=True)
    }
