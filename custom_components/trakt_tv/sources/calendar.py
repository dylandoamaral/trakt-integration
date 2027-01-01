"""Medias released soon, for the sections upcoming and all_upcoming."""

import logging
from asyncio import gather
from datetime import datetime
from typing import Any

from ..api.client import TraktClient
from ..configuration import Configuration
from ..exception import TraktNotFoundException
from ..models.kind import UPCOMING_KINDS, TraktKind
from ..models.media import Media, complete_medias
from ..utils import compute_calendar_args

LOGGER = logging.getLogger(__name__)

# Maximum number of days that Trakt returns for a calendar request
MAX_DAYS_PER_REQUEST = 33


async def fetch_upcoming(
    client: TraktClient, configuration: Configuration
) -> dict[str, list[Media]]:
    """Fetch the calendars of the shows and movies followed by the user."""
    return await _fetch_calendars(client, configuration, "upcoming", "my")


async def fetch_all_upcoming(
    client: TraktClient, configuration: Configuration
) -> dict[str, list[Media]]:
    """Fetch the calendars of every show and movie."""
    return await _fetch_calendars(client, configuration, "all_upcoming", "all")


async def fetch_calendar(
    client: TraktClient, root: str, path: str, from_date: str, nb_days: int
) -> list[dict[str, Any]]:
    """Fetch the raw medias of a calendar, for at most MAX_DAYS_PER_REQUEST days."""
    cache_key = f"user_calendar_{root}_{path}_{from_date}_{nb_days}"

    medias: list[dict[str, Any]] | None = client.cache.retrieve(cache_key)
    if medias is None:
        try:
            medias = await client.request(
                "get", f"calendars/{root}/{path}/{from_date}/{nb_days}?extended=full"
            )
        except TraktNotFoundException as err:
            # Trakt can stop serving a calendar, as it did for the DVD one. The other
            # errors are temporary, so they fail the refresh to keep the previous data.
            LOGGER.warning("Skipping calendar %s/%s: %s", root, path, err)
            return []
        client.cache.insert(cache_key, medias)

    return medias or []


async def _fetch_calendars(
    client: TraktClient, configuration: Configuration, source: str, root: str
) -> dict[str, list[Media]]:
    """Fetch the calendar of each configured kind."""
    options = configuration.get_options(source)
    kinds = [kind for kind in UPCOMING_KINDS if kind.value.identifier in options]

    async def fetch_kind(kind: TraktKind) -> list[Media]:
        kind_options = options[kind.value.identifier]
        calendars = await gather(
            *(
                fetch_calendar(client, root, kind.value.path, from_date, nb_days)
                for from_date, nb_days in compute_calendar_args(
                    kind_options["days_to_fetch"], MAX_DAYS_PER_REQUEST
                )
            )
        )
        raw_medias = [media for calendar in calendars for media in calendar]

        now = datetime.now(configuration.timezone)
        medias = [
            media
            for media in map(kind.value.model.from_trakt, raw_medias)
            if media.released and media.released >= now
        ]
        # The calendar starts yesterday, so only count the medias not released yet
        medias = medias[: kind_options["max_medias"]]
        await complete_medias(medias, client.tmdb, configuration.language)
        return medias

    medias = await gather(*(fetch_kind(kind) for kind in kinds))
    return {
        kind.value.identifier: kind_medias
        for kind, kind_medias in zip(kinds, medias, strict=True)
    }
