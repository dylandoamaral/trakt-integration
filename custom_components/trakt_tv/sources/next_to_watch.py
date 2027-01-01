"""Next episode of the shows that the user is watching."""

import logging
from asyncio import gather
from collections.abc import Collection
from datetime import datetime
from typing import Any

from ..api.cache import LONG_CACHE_EXPIRATION
from ..api.client import TraktClient
from ..configuration import Configuration
from ..exception import TraktException, TraktRateLimitException
from ..models.kind import NEXT_TO_WATCH_KINDS, TraktKind
from ..models.media import Media, Show, complete_medias
from ..utils import extract_value_from

LOGGER = logging.getLogger(__name__)

HIDDEN_SECTIONS = [
    "calendar",
    "progress_watched",
    "progress_watched_reset",
    "progress_collected",
    "dropped",
]


async def fetch_next_to_watch(
    client: TraktClient, configuration: Configuration
) -> dict[str, list[Media]]:
    """Fetch the next episodes for each configured kind."""
    options = configuration.get_options("next_to_watch")
    kinds = [kind for kind in NEXT_TO_WATCH_KINDS if kind.value.identifier in options]

    if not kinds:
        return {}

    # Fetch the shows once for every sensor, without those that none of them displays
    excluded_shows = {
        kind: set(options[kind.value.identifier]["exclude"]) for kind in kinds
    }
    raw_shows = await fetch_watched(
        client,
        excluded_shows=set.intersection(*excluded_shows.values()),
        exclude_finished=TraktKind.NEXT_TO_WATCH_UPCOMING not in kinds,
    )
    now = datetime.now(configuration.timezone)

    async def complete_kind(kind: TraktKind) -> list[Media]:
        # Each sensor has its own shows, because they are modified when completed
        shows = [
            Show.from_trakt(raw_show)
            for raw_show in raw_shows
            if raw_show["show"]["ids"]["slug"] not in excluded_shows[kind]
            and (kind == TraktKind.NEXT_TO_WATCH_UPCOMING or not raw_show["finished"])
        ]
        medias: list[Media] = [show for show in shows if _is_displayed(show, kind, now)]
        await complete_medias(medias, client.tmdb, configuration.language)
        return medias

    medias = await gather(*(complete_kind(kind) for kind in kinds))
    return {
        kind.value.identifier: kind_medias
        for kind, kind_medias in zip(kinds, medias, strict=True)
    }


def _is_displayed(show: Show, kind: TraktKind, now: datetime) -> bool:
    """Return whether the next episode should be displayed for this kind."""
    if kind == TraktKind.NEXT_TO_WATCH_ALL:
        return True
    if show.released is None:
        return False
    is_aired = show.released <= now
    return is_aired == (kind == TraktKind.NEXT_TO_WATCH_AIRED)


async def fetch_watched(
    client: TraktClient, excluded_shows: Collection[str], exclude_finished: bool
) -> list[dict[str, Any]]:
    """Fetch the watched shows that are neither hidden nor excluded."""
    # Workaround for a potential bug of the progress API, which returns hidden shows
    hidden_shows = await _fetch_hidden_shows(client)
    raw_shows = await client.get_all_pages("sync/watched/shows?extended=full,noseasons")

    async def add_next_episode(show: dict[str, Any]) -> dict[str, Any] | None:
        async with client.show_semaphore:
            try:
                ids = show["show"]["ids"]
                if ids["slug"] in excluded_shows or ids["trakt"] in hidden_shows:
                    return None
                return await _add_next_episode(client, show, exclude_finished)
            except TraktRateLimitException:
                # Fail the refresh to keep the previous data rather than dropping the
                # show from the sensor.
                raise
            except (TraktException, KeyError, TypeError) as err:
                slug = ((show.get("show") or {}).get("ids") or {}).get("slug")
                LOGGER.warning("Show %s can't be extracted because: %s", slug, err)
                return None

    shows = await gather(*(add_next_episode(show) for show in raw_shows))
    return [show for show in shows if show is not None]


async def _fetch_hidden_shows(client: TraktClient) -> list[int]:
    """Fetch the trakt ids of the shows hidden by the user."""
    cache_key = "user_hidden_shows"

    cached_shows: list[int] | None = client.cache.retrieve(cache_key)
    if cached_shows is not None:
        return cached_shows

    hidden_shows = []
    for section in HIDDEN_SECTIONS:
        try:
            items = await client.get_all_pages(f"users/hidden/{section}?type=show")
        except TraktRateLimitException:
            raise
        except TraktException as err:
            LOGGER.warning("Skipping hidden section %s: %s", section, err)
            continue
        hidden_shows.extend([item["show"]["ids"]["trakt"] for item in items])

    client.cache.insert(cache_key, hidden_shows)
    return hidden_shows


async def _add_next_episode(
    client: TraktClient, show: dict[str, Any], exclude_finished: bool
) -> dict[str, Any] | None:
    """Return the show with its next episode, or None if there is none to watch."""
    trakt_id = show["show"]["ids"]["trakt"]
    progress = await _fetch_progress(client, trakt_id, _get_activity(show))

    # These are always the same when the user is up-to-date
    is_finished = progress["aired"] == progress["completed"]
    if exclude_finished and is_finished:
        return None

    # Trakt returns null when no other episode is known, e.g. when the show has ended
    next_episode = extract_value_from(progress, ["next_episode"])
    if next_episode is None:
        return None

    episode = await _fetch_episode(
        client,
        trakt_id,
        extract_value_from(next_episode, ["season"]),
        extract_value_from(next_episode, ["number"]),
    )

    res = {**show, "episode": episode, "finished": is_finished}
    if episode and episode.get("first_aired") is not None:
        res["first_aired"] = episode["first_aired"]
    return res


def _get_activity(show: dict[str, Any]) -> tuple[str | None, ...]:
    """Get the dates that change when the user progress on a show changes."""
    return tuple(
        show.get(key) for key in ("last_watched_at", "last_updated_at", "reset_at")
    )


async def _fetch_progress(
    client: TraktClient, trakt_id: int, activity: tuple[str | None, ...]
) -> dict[str, Any]:
    """Fetch the progress on a show, again only if the user activity changed."""
    cache_key = f"show_progress_{trakt_id}"

    cached = client.cache.retrieve(cache_key, LONG_CACHE_EXPIRATION)
    if cached is not None and cached[0] == activity:
        cached_progress: dict[str, Any] = cached[1]
        return cached_progress

    progress: dict[str, Any] = await client.request(
        "get", f"shows/{trakt_id}/progress/watched"
    )
    client.cache.insert(cache_key, (activity, progress))
    return progress


async def _fetch_episode(
    client: TraktClient, trakt_id: int, season: int, number: int
) -> dict[str, Any] | None:
    """Fetch the information of an episode."""
    cache_key = f"show_info_{trakt_id}_{season}_{number}"

    episode: dict[str, Any] | None = client.cache.retrieve(
        cache_key, LONG_CACHE_EXPIRATION
    )
    if episode is None:
        episode = await client.request(
            "get",
            f"shows/{trakt_id}/seasons/{season}/episodes/{number}?extended=full",
        )
        client.cache.insert(cache_key, episode)

    return episode
