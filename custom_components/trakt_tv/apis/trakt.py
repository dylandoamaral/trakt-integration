"""API for TraktTV bound to Home Assistant OAuth."""

import asyncio
import logging
from asyncio import gather, sleep, timeout
from collections.abc import Mapping
from datetime import datetime
from time import time
from typing import Any, Dict
from zoneinfo import ZoneInfo

from aiohttp import ClientError, ClientResponseError, ClientSession
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.config_entry_oauth2_flow import OAuth2Session

from custom_components.trakt_tv.utils import compute_calendar_args

from ..configuration import Configuration
from ..const import API_HOST, DOMAIN
from ..exception import TraktException, TraktRateLimitException
from ..models.kind import BASIC_KINDS, UPCOMING_KINDS, TraktKind
from ..models.media import Medias
from ..utils import (
    LONG_CACHE_EXPIRATION,
    cache_insert,
    cache_prune,
    cache_retrieve,
    deserialize_json,
    extract_value_from,
)

LOGGER = logging.getLogger(__name__)

# Above this number of seconds, give up instead of waiting for the rate limit to end.
MAX_RATE_LIMIT_WAIT = 30

# Trakt caps the page size at 250 items, whatever the requested limit is.
MAX_PAGE_SIZE = 250

# Statuses of the token endpoint meaning that the refresh token is rejected for good.
REJECTED_TOKEN_STATUSES = (400, 401)


class TraktApi:
    """Provide TraktTV authentication tied to an OAuth2 based config entry."""

    def __init__(
        self,
        websession: ClientSession,
        oauth_session: OAuth2Session,
        hass: HomeAssistant,
    ):
        """Initialize TraktTV auth."""
        self.web_session = websession
        self.host = API_HOST
        self.oauth_session = oauth_session
        self.hass = hass
        self._semaphore = asyncio.Semaphore(4)

    def cache(self) -> Dict[str, Any]:
        """Return the cache, shared between the refreshes."""
        return self.hass.data[DOMAIN].setdefault("cache", {})

    async def async_get_access_token(self) -> str:
        """
        Return a valid access token, refreshing it if needed.

        :raises ConfigEntryAuthFailed: If the user has to sign in again
        :raises TraktException: If the refresh failed because of a temporary error
        """
        if not self.oauth_session.valid_token:
            try:
                await self.oauth_session.async_ensure_token_valid()
            except ClientError as err:
                if (
                    isinstance(err, ClientResponseError)
                    and err.status in REJECTED_TOKEN_STATUSES
                ):
                    raise ConfigEntryAuthFailed(
                        "Trakt rejected the refresh token, please sign in again"
                    ) from err
                raise TraktException(f"Can't refresh the access token: {err}") from err

        return self.oauth_session.token["access_token"]

    async def retry_request(self, wait_time, response, method, url, retry, **kwargs):
        """Retry a request {retry} times before logging an error and raising an exception."""
        content = await response.text()
        error = f"Can't request {url} with {method} because it returns a {response.status} status code with content {content}."

        if retry > 0:
            retry = retry - 1
            guidance = f"Retrying at least {retry} time(s)."
            LOGGER.warn(f"{error} {guidance}")
            await sleep(wait_time)
            return await self.request_with_headers(method, url, retry, **kwargs)
        else:
            guidance = f"Too many retries, if you find this error, please raise an issue at https://github.com/dylandoamaral/trakt-integration/issues."
            raise TraktException(f"{error} {guidance}")

    def raise_if_rate_limited(self, url: str) -> None:
        """Avoid sending a request while Trakt is asking us to wait."""
        wait_time = self.hass.data[DOMAIN].get("rate_limited_until", 0) - time()
        if wait_time > 0:
            raise TraktRateLimitException(
                f"Request to {url} skipped because of the rate limit (429), "
                f"next request allowed in {wait_time:.0f}s."
            )

    async def request(
        self, method: str, url: str, retry: int = 10, **kwargs: Any
    ) -> Any:
        """Make a request and return its deserialized body."""
        body, _ = await self.request_with_headers(method, url, retry, **kwargs)
        return body

    async def get_all_pages(self, url: str) -> list[dict[str, Any]]:
        """Get the items of every page of a paginated endpoint."""
        separator = "&" if "?" in url else "?"
        items = []
        page = 1
        page_count = 1

        while page <= page_count:
            page_items, headers = await self.request_with_headers(
                "get", f"{url}{separator}page={page}&limit={MAX_PAGE_SIZE}"
            )
            if not page_items:
                break

            items.extend(page_items)
            # Rely on the header rather than on the size of the page because Trakt can
            # apply a lower limit than the requested one.
            page_count = int(headers.get("X-Pagination-Page-Count", 1))
            page += 1

        return items

    async def request_with_headers(
        self, method: str, url: str, retry: int = 10, **kwargs: Any
    ) -> tuple[Any, Mapping[str, str]]:
        """Make a request and return its deserialized body with the response headers."""
        self.raise_if_rate_limited(url)
        access_token = await self.async_get_access_token()
        client_id = self.hass.data[DOMAIN]["configuration"]["client_id"]
        headers = {
            **kwargs.get("headers", {}),
            "Content-Type": "application/json",
            "Authorization": f"Bearer {access_token}",
            "trakt-api-version": "2",
            "trakt-api-key": client_id,
        }

        response = await self.web_session.request(
            method,
            f"{self.host}/{url}",
            **kwargs,
            headers=headers,
        )

        async with response:
            if response.ok:
                text = await response.text()
                return deserialize_json(text), response.headers

            elif response.status == 429:
                wait_time = int(response.headers.get("Retry-After", 60))

                if wait_time > MAX_RATE_LIMIT_WAIT:
                    self.hass.data[DOMAIN]["rate_limited_until"] = time() + wait_time
                    raise TraktRateLimitException(
                        f"Rate limit (429) reached on {url}. "
                        f"Requested wait time of {wait_time}s is too long for initialization."
                    )

                return await self.retry_request(
                    wait_time + 2, response, method, url, retry, **kwargs
                )

            else:
                content = await response.text()
                raise TraktException(
                    f"HTTP {response.status} API Error on {url}. Content: {content}"
                )

    async def fetch_calendar(
        self, path: str, from_date: str, nb_days: int, all_medias: bool
    ):
        root = "all" if all_medias else "my"
        cache_key = f"user_calendar_{root}_{path}_{from_date}_{nb_days}"

        maybe_answer = cache_retrieve(self.cache(), cache_key)
        if maybe_answer is not None:
            return maybe_answer

        response = await self.request(
            "get", f"calendars/{root}/{path}/{from_date}/{nb_days}"
        )

        cache_insert(self.cache(), cache_key, response)

        return response

    def is_show_excluded(self, show, excluded_shows: list, hidden_shows: list) -> bool:
        """Check if a show should be excluded or not."""
        try:
            ids = show["show"]["ids"]
            return ids["slug"] in excluded_shows or ids["trakt"] in hidden_shows
        except IndexError:
            return False

    def is_show_finished(self, show) -> bool:
        """Check if a show is finished or not."""
        try:
            return show["aired"] == show["completed"]
        except KeyError:
            return False

    async def fetch_watched(
        self, excluded_shows: list, excluded_finished: bool = False
    ):
        """First, let's retrieve hidden items from user as a workaround for a potential bug in show progress_watch API"""
        cache_key = f"user_hidden_shows"

        maybe_answer = cache_retrieve(self.cache(), cache_key)
        if maybe_answer is not None:
            hidden_shows = maybe_answer
        else:
            hidden_shows = []
            for section in [
                "calendar",
                "progress_watched",
                "progress_watched_reset",
                "progress_collected",
                "dropped",
            ]:
                try:
                    hidden_items = await self.get_all_pages(
                        f"users/hidden/{section}?type=show"
                    )
                except TraktRateLimitException:
                    raise
                except TraktException as err:
                    LOGGER.warning("Skipping hidden section %s: %s", section, err)
                    continue
                if hidden_items is not None:
                    for hidden_item in hidden_items:
                        try:
                            trakt_id = hidden_item["show"]["ids"]["trakt"]
                            hidden_shows.append(trakt_id)
                        except IndexError:
                            LOGGER.error(
                                "Error while trying to retrieve hidden items in section %s",
                                section,
                            )
            cache_insert(self.cache(), cache_key, hidden_shows)

        """Then, let's retrieve progress for current user by removing hidden or excluded shows"""
        raw_shows = await self.get_all_pages("sync/watched/shows?extended=noseasons")
        raw_medias = []

        # Semaphore to avoid hammering Trakt API and triggering 429s.
        # 5 concurrent requests is a safe ceiling given Trakt's rate limits.
        semaphore = asyncio.Semaphore(5)

        async def process_show(show):
            async with semaphore:
                try:
                    ids = extract_value_from(show, ["show", "ids"])
                    identifier = extract_value_from(ids, ["slug"])
                except Exception as e:
                    LOGGER.warning(f"Raw show {show} can't be extracted because: {e}")
                    return None

                try:
                    is_excluded = self.is_show_excluded(
                        show, excluded_shows, hidden_shows
                    )

                    if is_excluded:
                        return None

                    trakt_identifier = extract_value_from(ids, ["trakt"])

                    raw_show_progress = await self.fetch_show_progress(
                        trakt_identifier, self.get_show_activity(show)
                    )
                    is_finished = self.is_show_finished(raw_show_progress)

                    """aired date and completed date will always be the same for next to watch tvshows if you're up-to-date"""
                    if excluded_finished and is_finished:
                        return None

                    raw_next_episode = await self.fetch_show_informations(
                        trakt_identifier,
                        extract_value_from(
                            raw_show_progress, ["next_episode", "season"]
                        ),
                        extract_value_from(
                            raw_show_progress, ["next_episode", "number"]
                        ),
                    )

                    show["episode"] = raw_next_episode

                    if (
                        raw_next_episode
                        and raw_next_episode.get("first_aired") is not None
                    ):
                        show["first_aired"] = raw_next_episode["first_aired"]

                    return show
                except IndexError:
                    LOGGER.warning(f"Show {identifier} doesn't contain any trakt ID")
                    return None
                except TraktRateLimitException:
                    # Fail the refresh to keep the previous data rather than
                    # dropping the show from the sensor.
                    raise
                except TraktException as e:
                    LOGGER.warning(f"Show {identifier} can't be extracted because: {e}")
                    return None
                except TypeError as e:
                    LOGGER.warning(f"Show {identifier} can't be extracted because: {e}")
                    return None
                except KeyError as e:
                    LOGGER.warning(f"Show {identifier} can't be extracted because: {e}")
                    return None

        async def process_show_with_limit(show):
            async with self._semaphore:
                return await process_show(show)

        results = await gather(
            *[process_show_with_limit(show) for show in raw_shows or []]
        )
        raw_medias = [r for r in results if r is not None]
        return raw_medias

    def get_show_activity(self, show: dict[str, Any]) -> tuple[str | None, ...]:
        """Get the dates that change when the user progress on a show changes."""
        return tuple(
            show.get(key) for key in ("last_watched_at", "last_updated_at", "reset_at")
        )

    async def fetch_show_progress(
        self, id: str, activity: tuple[str | None, ...]
    ) -> dict[str, Any]:
        """Fetch the progress on a show, again only if the user activity changed."""
        cache_key = f"show_progress_{id}"

        maybe_answer = cache_retrieve(self.cache(), cache_key, LONG_CACHE_EXPIRATION)
        if maybe_answer is not None:
            cached_activity, progress = maybe_answer
            if cached_activity == activity:
                return progress

        response = await self.request("get", f"shows/{id}/progress/watched")

        cache_insert(self.cache(), cache_key, (activity, response))

        return response

    async def fetch_show_informations(
        self, show_id: str, season_nbr: str, episode_nbr: str
    ):
        cache_key = f"show_info_{show_id}_{season_nbr}_{episode_nbr}"

        maybe_answer = cache_retrieve(self.cache(), cache_key, LONG_CACHE_EXPIRATION)
        if maybe_answer is not None:
            return maybe_answer

        response = await self.request(
            "get",
            f"shows/{show_id}/seasons/{season_nbr}/episodes/{episode_nbr}?extended=full",
        )

        if response is not None:
            cache_insert(self.cache(), cache_key, response)

        return response

    async def fetch_upcoming(
        self,
        trakt_kind: TraktKind,
        all_medias: bool,
        next_to_watch: bool,
        only_aired: bool,
        only_upcoming: bool,
    ):
        """
        Fetch the calendar of the user trakt account based on the trak_type containing
        the calendar type.

        Since the maximum number of days to fetch using trakt API is 33 days, we have to
        make multiple API calls if we want to retrieve a larger amount of time.

        :param trak_type: The TraktKind describing which calendar we should request
        """
        configuration = Configuration(data=self.hass.data)
        path = trakt_kind.value.path
        identifier = trakt_kind.value.identifier

        upcoming_identifier_exists = configuration.upcoming_identifier_exists(
            identifier, all_medias
        )
        next_to_watch_identifier_exists = configuration.next_to_watch_identifier_exists(
            identifier
        )

        if (next_to_watch and (not next_to_watch_identifier_exists)) or (
            (not next_to_watch) and (not upcoming_identifier_exists)
        ):
            return None

        configuration = Configuration(data=self.hass.data)

        max_medias = configuration.get_upcoming_max_medias(identifier, all_medias)
        language = configuration.get_language()

        if next_to_watch:
            excluded_shows = configuration.get_exclude_shows(identifier)
            raw_medias = await self.fetch_watched(excluded_shows, not only_upcoming)
        else:
            days_to_fetch = configuration.get_upcoming_days_to_fetch(
                identifier, all_medias
            )
            calendar_args = compute_calendar_args(days_to_fetch, 33)
            data = await gather(
                *[
                    self.fetch_calendar(path, args[0], args[1], all_medias)
                    for args in calendar_args
                ]
            )
            raw_medias = [media for medias in data for media in medias]
            raw_medias = raw_medias[0:max_medias]

        medias = [trakt_kind.value.model.from_trakt(media) for media in raw_medias]

        timezone = ZoneInfo(configuration.get_timezone())
        now = datetime.now(timezone)

        if next_to_watch:
            if only_aired:
                new_medias = [
                    media
                    for media in medias
                    if media.released and media.released <= now
                ]
            elif only_upcoming:
                new_medias = [
                    media for media in medias if media.released and media.released > now
                ]
            else:
                new_medias = medias
        else:
            new_medias = [
                media for media in medias if media.released and media.released >= now
            ]

        await gather(*[media.get_more_information(language) for media in new_medias])

        return trakt_kind, Medias(new_medias)

    async def fetch_next_to_watch(
        self,
        configured_kind: TraktKind,
        only_aired: bool = False,
        only_upcoming: bool = False,
    ):
        data = await self.fetch_upcoming(
            configured_kind,
            False,
            True,
            only_aired,
            only_upcoming,
        )

        if data is None:
            return {}

        return dict([data])

    async def fetch_upcomings(
        self, configured_kinds: list[TraktKind], all_medias: bool
    ):
        kinds = []

        for kind in configured_kinds:
            if kind in UPCOMING_KINDS:
                kinds.append(kind)
            else:
                LOGGER.warn(
                    f"Upcomings doesn't support {kind}, you should remove it from the configuration."
                )

        data = await gather(
            *[
                self.fetch_upcoming(kind, all_medias, False, False, False)
                for kind in kinds
            ]
        )
        data = filter(lambda x: x is not None, data)
        return {trakt_kind: medias for trakt_kind, medias in data}

    async def fetch_recommendation(self, path: str, max_items: int):
        return await self.request(
            "get", f"recommendations/{path}?limit={max_items}&ignore_collected=false"
        )

    async def fetch_recommendations(self, configured_kinds: list[TraktKind]):
        kinds = []

        for kind in configured_kinds:
            if kind in BASIC_KINDS:
                kinds.append(kind)
            else:
                LOGGER.warn(
                    f"Recommendation doesn't support {kind}, you should remove it from the configuration."
                )

        configuration = Configuration(data=self.hass.data)
        language = configuration.get_language()
        data = await gather(
            *[
                self.fetch_recommendation(
                    kind.value.path,
                    configuration.get_recommendation_max_medias(kind.value.identifier),
                )
                for kind in kinds
            ]
        )

        res = {}

        for trakt_kind, raw_medias in zip(kinds, data):
            if raw_medias is not None:
                medias = [
                    trakt_kind.value.model.from_trakt(media) for media in raw_medias
                ]
                await gather(
                    *[media.get_more_information(language) for media in medias]
                )
                res[trakt_kind] = Medias(medias)

        return res

    async def fetch_list(
        self,
        path: str,
        list_id: str,
        is_user_path: bool,
        max_items: int,
        media_type: str,
    ):
        """Fetch the list. If is_user_path is True, the list will be fetched from the user end-point"""
        # Add the user path if needed
        if is_user_path:
            path = f"users/me/{path}"

            # Drop /lists and /items from the path if fetching watchlist or favorites, Trakt API has a different path for these
            if list_id in ["watchlist", "favorites"]:
                path = path.replace("/lists", "").replace("/items", "")
        else:
            # Check that the list_id is numeric for public lists
            if not list_id.isnumeric():
                LOGGER.warn(
                    f"Public lists only support numeric list_id, {list_id} is not valid"
                )
                return None

        # Replace the list_id in the path
        path = path.replace("{list_id}", list_id)

        # Add media type filter to the path
        if media_type:
            # Check if the media type is supported
            if Medias.trakt_to_class(media_type):
                path = f"{path}/{media_type}"
            else:
                LOGGER.warn(f"Filtering list on {media_type} is not supported")
                return None

        # Add extended info used for sorting
        path = f"{path}?extended=full"

        return await self.get_all_pages(path)

    async def fetch_lists(self, configured_kind: TraktKind):

        # Get config for all lists
        configuration = Configuration(data=self.hass.data)
        lists = configuration.get_sensor_config(configured_kind.value.identifier)

        # Fetch the lists
        data = await gather(
            *[
                self.fetch_list(
                    configured_kind.value.path,
                    list_config["list_id"],
                    list_config["private_list"],
                    list_config["max_medias"],
                    list_config["media_type"],
                )
                for list_config in lists
            ]
        )

        # Process the results
        language = configuration.get_language()

        res = {}
        for list_config, raw_medias in zip(lists, data):
            if raw_medias is not None:
                medias = []
                for media in raw_medias:
                    # Get model based on media type in data
                    media_type = media.get("type")
                    model = Medias.trakt_to_class(media_type)

                    if model:
                        medias.append(model.from_trakt(media))
                    else:
                        LOGGER.warn(
                            f"Media type {media_type} in {list_config['friendly_name']} is not supported"
                        )

                if not medias:
                    LOGGER.warn(
                        f"No entries found for list {list_config['friendly_name']}"
                    )
                    continue

                await gather(
                    *[media.get_more_information(language) for media in medias]
                )
                res[list_config["friendly_name"]] = Medias(medias)

        return {configured_kind: res}

    async def fetch_stats(self):
        # Load data
        data = await self.request("get", f"users/me/stats")

        # Flatten data dictionary
        stats = {}
        for key, value in data.items():
            if isinstance(value, dict):
                for sub_key, sub_value in value.items():
                    stats[f"{key}_{sub_key}"] = sub_value
            else:
                stats[key] = value

        return stats

    async def fetch_anticipated(self, path: str, limit: int, ignore_collected: bool):
        return await self.request(
            "get",
            f"{path}/anticipated?limit={limit}&ignore_collected={ignore_collected}",
        )

    async def fetch_anticipated_medias(self, configured_kinds: list[TraktKind]):
        from ..models.kind import ANTICIPATED_KINDS

        kinds = []
        for kind in configured_kinds:
            if kind in ANTICIPATED_KINDS:
                kinds.append(kind)
            else:
                LOGGER.warn(
                    f"Anticipated doesn't support {kind}, you should remove it from the configuration."
                )

        configuration = Configuration(data=self.hass.data)
        language = configuration.get_language()
        data = await gather(
            *[
                self.fetch_anticipated(
                    kind.value.path,
                    configuration.get_anticipated_max_medias(kind.value.identifier),
                    configuration.anticipated_exclude_collected(kind.value.identifier),
                )
                for kind in kinds
            ]
        )

        res = {}

        for trakt_kind, raw_medias in zip(kinds, data):
            if raw_medias is not None:
                medias = [
                    trakt_kind.value.model.from_trakt(
                        media[trakt_kind.value.identifier]
                    )
                    for media in raw_medias
                ]
                await gather(
                    *[media.get_more_information(language) for media in medias]
                )
                res[trakt_kind] = Medias(medias)

        return res

    async def fetch_watchlist_movies(self):
        configuration = Configuration(data=self.hass.data)
        language = configuration.get_language()

        identifier = "movie"
        sort_by = configuration.get_watchlist_sort_by(identifier)
        sort_order = configuration.get_watchlist_sort_order(identifier)

        # The API does not support sorting by rating, so we handle it manually later
        api_sort_by = sort_by if sort_by != "rating" else "released"

        raw_medias = await self.get_all_pages(
            f"users/me/watchlist/movies/{api_sort_by}?extended=full"
        )

        if raw_medias is None:
            return {}

        medias = [
            TraktKind.MOVIE.value.model.from_trakt(media["movie"])
            for media in raw_medias
        ]

        # Filtering for "only_unwatched"
        only_unwatched = configuration.is_watchlist_only_unwatched(identifier)
        if only_unwatched:
            watched_movies = await self.get_all_pages("sync/watched/movies")
            collected_movies = await self.get_all_pages("sync/collection/movies")

            watched_ids = (
                {movie["movie"]["ids"]["trakt"] for movie in watched_movies}
                if watched_movies
                else set()
            )
            collected_ids = (
                {movie["movie"]["ids"]["trakt"] for movie in collected_movies}
                if collected_movies
                else set()
            )

            if watched_ids or collected_ids:
                unwatched_medias = []
                for media in medias:
                    if (
                        media.ids.trakt not in watched_ids
                        and media.ids.trakt not in collected_ids
                    ):
                        unwatched_medias.append(media)
                medias = unwatched_medias

        # Filtering for "only_released"
        only_released = configuration.is_watchlist_only_released(identifier)
        if only_released:
            timezone = ZoneInfo(configuration.get_timezone())
            now = datetime.now(timezone)
            medias = [
                media for media in medias if media.released and media.released <= now
            ]

        # Manual sorting for "rating" or applying sort_order for API-sorted results
        if sort_by == "rating":
            medias.sort(key=lambda m: m.rating or 0, reverse=(sort_order == "desc"))
        elif sort_order == "desc":
            medias.reverse()

        # Slicing to max_medias
        max_medias = configuration.get_watchlist_max_medias(identifier)
        medias = medias[:max_medias]

        await gather(*[media.get_more_information(language) for media in medias])

        return {TraktKind.MOVIE: Medias(medias)}

    async def fetch_watchlist_shows(self):
        configuration = Configuration(data=self.hass.data)
        language = configuration.get_language()

        identifier = "show"
        sort_by = configuration.get_watchlist_sort_by(identifier)
        sort_order = configuration.get_watchlist_sort_order(identifier)

        # The API does not support sorting by rating, so we handle it manually later
        api_sort_by = sort_by if sort_by != "rating" else "released"

        raw_medias = await self.get_all_pages(
            f"users/me/watchlist/shows/{api_sort_by}?extended=full"
        )

        if raw_medias is None:
            return {}

        medias = [
            TraktKind.SHOW.value.model.from_trakt(media["show"]) for media in raw_medias
        ]

        # Filtering for "only_unwatched"
        only_unwatched = configuration.is_watchlist_only_unwatched(identifier)
        if only_unwatched:
            watched_shows = await self.get_all_pages(
                "sync/watched/shows?extended=noseasons"
            )
            collected_shows = await self.get_all_pages("sync/collection/shows")

            watched_ids = (
                {show["show"]["ids"]["trakt"] for show in watched_shows}
                if watched_shows
                else set()
            )
            collected_ids = (
                {show["show"]["ids"]["trakt"] for show in collected_shows}
                if collected_shows
                else set()
            )

            if watched_ids or collected_ids:
                unwatched_medias = []
                for media in medias:
                    if (
                        media.ids.trakt not in watched_ids
                        and media.ids.trakt not in collected_ids
                    ):
                        unwatched_medias.append(media)
                medias = unwatched_medias

        # Filtering for "only_released"
        only_released = configuration.is_watchlist_only_released(identifier)
        if only_released:
            timezone = ZoneInfo(configuration.get_timezone())
            now = datetime.now(timezone)
            medias = [
                media for media in medias if media.released and media.released <= now
            ]

        # Manual sorting for "rating" or applying sort_order for API-sorted results
        if sort_by == "rating":
            medias.sort(key=lambda m: m.rating or 0, reverse=(sort_order == "desc"))
        elif sort_order == "desc":
            medias.reverse()

        # Slicing to max_medias
        max_medias = configuration.get_watchlist_max_medias(identifier)
        medias = medias[:max_medias]

        await gather(*[media.get_more_information(language) for media in medias])

        return {TraktKind.SHOW: Medias(medias)}

    async def fetch_watchlist(self):
        configuration = Configuration(data=self.hass.data)
        res = {}

        if configuration.watchlist_identifier_exists("movie"):
            res.update(await self.fetch_watchlist_movies())

        if configuration.watchlist_identifier_exists("show"):
            res.update(await self.fetch_watchlist_shows())

        return res

    async def fetch_collection(self):
        configuration = Configuration(data=self.hass.data)
        language = configuration.get_language()
        res = {}

        for identifier, trakt_kind, path in [
            ("movie", TraktKind.MOVIE, "movies"),
            ("show", TraktKind.SHOW, "shows"),
        ]:
            if not configuration.collection_identifier_exists(identifier):
                continue

            max_medias = configuration.get_collection_max_medias(identifier)
            raw_medias = []
            page = 1

            while len(raw_medias) < max_medias:
                page_limit = min(100, max_medias - len(raw_medias))
                page_medias = await self.request(
                    "get",
                    f"sync/collection/{path}?extended=full"
                    f"&page={page}&limit={page_limit}",
                )

                if not page_medias:
                    break

                raw_medias.extend(page_medias[:page_limit])

                if len(page_medias) < page_limit:
                    break

                page += 1

            medias = [
                trakt_kind.value.model.from_trakt(media[identifier])
                for media in raw_medias
            ]

            await gather(*[media.get_more_information(language) for media in medias])
            res[trakt_kind] = Medias(medias[:max_medias])

        return res

    async def retrieve_data(self):
        async with timeout(1800):
            # Refresh the token before starting the parallel requests, otherwise each
            # of them would retry a failing refresh.
            await self.async_get_access_token()

            configuration = Configuration(data=self.hass.data)

            sources = []
            coroutine_sources_data = []

            source_function = {
                "upcoming": lambda kinds: self.fetch_upcomings(
                    configured_kinds=kinds,
                    all_medias=False,
                ),
                "all_upcoming": lambda kinds: self.fetch_upcomings(
                    configured_kinds=kinds,
                    all_medias=True,
                ),
                "recommendation": lambda kinds: self.fetch_recommendations(
                    configured_kinds=kinds,
                ),
                "anticipated": lambda kinds: self.fetch_anticipated_medias(
                    configured_kinds=kinds,
                ),
                "all": lambda: self.fetch_next_to_watch(
                    configured_kind=TraktKind.NEXT_TO_WATCH_ALL,
                ),
                "only_aired": lambda: self.fetch_next_to_watch(
                    configured_kind=TraktKind.NEXT_TO_WATCH_AIRED,
                    only_aired=True,
                ),
                "only_upcoming": lambda: self.fetch_next_to_watch(
                    configured_kind=TraktKind.NEXT_TO_WATCH_UPCOMING,
                    only_upcoming=True,
                ),
                "lists": lambda: self.fetch_lists(
                    configured_kind=TraktKind.LIST,
                ),
                "stats": lambda: self.fetch_stats(),
            }

            """First, let's configure which sensors we need depending on configuration"""
            for source in [
                "upcoming",
                "all_upcoming",
                "recommendation",
                "anticipated",
            ]:
                if configuration.source_exists(source):
                    sources.append(source)
                    kinds = configuration.get_kinds(source)
                    coroutine_sources_data.append(source_function.get(source)(kinds))

            if configuration.source_exists("watchlist"):
                sources.append("watchlist")
                coroutine_sources_data.append(self.fetch_watchlist())

            if configuration.source_exists("collection"):
                sources.append("collection")
                coroutine_sources_data.append(self.fetch_collection())

            """Then, let's add the next to watch sensors if needed"""
            for sub_source in [
                "all",
                "only_aired",
                "only_upcoming",
            ]:
                if configuration.next_to_watch_identifier_exists(sub_source):
                    sources.append(sub_source)
                    coroutine_sources_data.append(source_function.get(sub_source)())

            """Add the lists sensors"""
            if configuration.source_exists("lists"):
                sources.append("lists")
                coroutine_sources_data.append(source_function.get("lists")())

            """ Add user stats """
            if configuration.source_exists("stats"):
                sources.append("stats")
                coroutine_sources_data.append(source_function.get("stats")())

            sources_data = await gather(*coroutine_sources_data)
            cache_prune(self.cache())

            return {
                source: source_data
                for source, source_data in zip(sources, sources_data)
            }
