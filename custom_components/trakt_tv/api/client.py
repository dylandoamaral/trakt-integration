"""HTTP client of the Trakt API, authenticated with the OAuth session of a user."""

import logging
from asyncio import Semaphore, sleep
from collections.abc import Mapping
from dataclasses import dataclass, field
from time import time
from typing import Any

from aiohttp import ClientError, ClientResponse, ClientResponseError, ClientSession
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.config_entry_oauth2_flow import OAuth2Session

from ..const import API_HOST
from ..exception import TraktException, TraktNotFoundException, TraktRateLimitException
from ..utils import deserialize_json
from .cache import Cache
from .tmdb import TmdbClient

LOGGER = logging.getLogger(__name__)

# Above this number of seconds, give up instead of waiting for the rate limit to end.
MAX_RATE_LIMIT_WAIT = 30

# Number of times a rate limited request is sent again before giving up.
MAX_RETRIES = 10

# Trakt caps the page size at 250 items, whatever the requested limit is.
MAX_PAGE_SIZE = 250

# Number of shows processed at the same time, to avoid reaching the rate limit.
MAX_CONCURRENT_SHOWS = 4

# Statuses of the token endpoint meaning that the refresh token is rejected for good.
REJECTED_TOKEN_STATUSES = (400, 401)


@dataclass
class ClientState:
    """What has to survive when Home Assistant sets up an account again."""

    cache: Cache = field(default_factory=Cache)
    tmdb_cache: Cache = field(default_factory=Cache)
    rate_limited_until: float = 0


class TraktClient:
    """Send requests to Trakt on behalf of a user."""

    def __init__(
        self,
        web_session: ClientSession,
        oauth_session: OAuth2Session,
        client_id: str,
        state: ClientState,
    ) -> None:
        """Initialize the client of an account."""
        self.web_session = web_session
        self.oauth_session = oauth_session
        self.client_id = client_id
        self.state = state
        self.tmdb = TmdbClient(web_session, state.tmdb_cache)
        self.show_semaphore = Semaphore(MAX_CONCURRENT_SHOWS)

    @property
    def cache(self) -> Cache:
        """Return the cache, shared between the refreshes."""
        return self.state.cache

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

        access_token: str = self.oauth_session.token["access_token"]
        return access_token

    async def request(self, method: str, url: str) -> Any:
        """Make a request and return its deserialized body."""
        body, _ = await self.request_with_headers(method, url)
        return body

    async def get_all_pages(self, url: str) -> list[Any]:
        """Get the items of every page of a paginated endpoint."""
        separator = "&" if "?" in url else "?"
        items: list[Any] = []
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
        self, method: str, url: str, retries: int = MAX_RETRIES
    ) -> tuple[Any, Mapping[str, str]]:
        """Make a request and return its deserialized body with the response headers."""
        self._raise_if_rate_limited(url)
        access_token = await self.async_get_access_token()
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {access_token}",
            "trakt-api-version": "2",
            "trakt-api-key": self.client_id,
        }

        response = await self.web_session.request(
            method, f"{API_HOST}/{url}", headers=headers
        )

        async with response:
            if response.ok:
                return deserialize_json(await response.text()), response.headers

            if response.status != 429:
                content = await response.text()
                error = f"HTTP {response.status} API Error on {url}. Content: {content}"
                if response.status == 404:
                    raise TraktNotFoundException(error)
                raise TraktException(error)

            await self._wait_for_rate_limit(response, method, url, retries)

        return await self.request_with_headers(method, url, retries - 1)

    def _raise_if_rate_limited(self, url: str) -> None:
        """Avoid sending a request while Trakt is asking us to wait."""
        wait_time = self.state.rate_limited_until - time()
        if wait_time > 0:
            raise TraktRateLimitException(
                f"Request to {url} skipped because of the rate limit (429), "
                f"next request allowed in {wait_time:.0f}s."
            )

    async def _wait_for_rate_limit(
        self, response: ClientResponse, method: str, url: str, retries: int
    ) -> None:
        """Wait as long as asked by Trakt, or raise if it is not worth waiting."""
        wait_time = int(response.headers.get("Retry-After", 60))

        if wait_time > MAX_RATE_LIMIT_WAIT:
            self.state.rate_limited_until = time() + wait_time
            raise TraktRateLimitException(
                f"Rate limit (429) reached on {url}. "
                f"Requested wait time of {wait_time}s is too long for initialization."
            )

        content = await response.text()
        error = (
            f"Can't request {url} with {method} because it returns a "
            f"{response.status} status code with content {content}."
        )
        if retries <= 0:
            raise TraktException(
                f"{error} Too many retries, if you find this error, please raise an "
                "issue at https://github.com/dylandoamaral/trakt-integration/issues."
            )

        LOGGER.warning("%s Retrying at most %s time(s).", error, retries)
        await sleep(wait_time + 2)
