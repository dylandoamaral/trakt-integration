"""Medias the most anticipated by the users of Trakt."""

from asyncio import gather

from ..api.client import TraktClient
from ..configuration import Configuration
from ..models.kind import BASIC_KINDS, TraktKind
from ..models.media import Media, complete_medias


async def fetch_anticipated(
    client: TraktClient, configuration: Configuration
) -> dict[str, list[Media]]:
    """Fetch the anticipated medias of each configured kind."""
    options = configuration.get_options("anticipated")
    kinds = [kind for kind in BASIC_KINDS if kind.value.identifier in options]

    async def fetch_kind(kind: TraktKind) -> list[Media]:
        identifier = kind.value.identifier
        raw_medias = await client.request(
            "get",
            f"{kind.value.path}/anticipated"
            f"?limit={options[identifier]['max_medias']}"
            f"&ignore_collected={options[identifier]['exclude_collected']}"
            "&extended=full",
        )
        medias = [
            kind.value.model.from_trakt(media[identifier]) for media in raw_medias or []
        ]
        await complete_medias(medias, client.tmdb, configuration.language)
        return medias

    medias = await gather(*(fetch_kind(kind) for kind in kinds))
    return {
        kind.value.identifier: kind_medias
        for kind, kind_medias in zip(kinds, medias, strict=True)
    }
