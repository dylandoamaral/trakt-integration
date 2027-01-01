"""Client of the TMDB API."""

from typing import Any

from aiohttp import ClientSession

from ..const import TMDB_HOST, TMDB_TOKEN
from .cache import TMDB_CACHE_EXPIRATION, Cache


class TmdbClient:
    """Get information about medias from TMDB, keeping the answers in a cache."""

    def __init__(self, web_session: ClientSession, cache: Cache) -> None:
        """Initialize the client."""
        self.web_session = web_session
        self.cache = cache

    async def get_movie_data(
        self, tmdb_id: int | None, language: str
    ) -> dict[str, Any]:
        """
        Get information about a movie.

        :param tmdb_id: The ID of the movie
        :param language: The favorite language of the user
        """
        return await self._get_media_data("movie", "", tmdb_id, language)

    async def get_show_data(self, tmdb_id: int | None, language: str) -> dict[str, Any]:
        """
        Get information about a show.

        :param tmdb_id: The ID of the show
        :param language: The favorite language of the user
        """
        return await self._get_media_data("tv", "", tmdb_id, language)

    async def get_movie_trailer(self, tmdb_id: int | None, language: str) -> str | None:
        """
        Get the trailer url of a movie.

        :param tmdb_id: The ID of the movie
        :param language: The favorite language of the user
        """
        data = await self._get_media_data("movie", "/videos", tmdb_id, language)
        return _extract_trailer_from_data(data)

    async def get_show_trailer(self, tmdb_id: int | None, language: str) -> str | None:
        """
        Get the trailer url of a show.

        :param tmdb_id: The ID of the show
        :param language: The favorite language of the user
        """
        data = await self._get_media_data("tv", "/videos", tmdb_id, language)
        return _extract_trailer_from_data(data)

    async def _get_media_data(
        self, kind: str, suffix: str, tmdb_id: int | None, language: str
    ) -> dict[str, Any]:
        """
        Get information about a kind of media.

        :param kind: The kind of media
        :param suffix: The end of the route
        :param tmdb_id: The ID of the media, unknown by Trakt for some of them
        :param language: The favorite language of the user
        """
        if tmdb_id is None:
            return {}

        path = f"{kind}/{tmdb_id}{suffix}"
        cache_key = f"{path}_{language}"
        cached: dict[str, Any] | None = self.cache.retrieve(
            cache_key, TMDB_CACHE_EXPIRATION
        )
        if cached is not None:
            return cached

        response = await self.web_session.request(
            "get", f"{TMDB_HOST}/3/{path}?api_key={TMDB_TOKEN}&language={language}"
        )
        async with response:
            data: dict[str, Any] = await response.json()
            # An error can be temporary, so ask again at the next refresh
            if response.ok:
                self.cache.insert(cache_key, data)
            return data


def _extract_trailer_from_data(data: dict[str, Any]) -> str | None:
    """Extract trailer data from video data."""
    videos = data.get("results", [])

    for video in videos:
        site = video.get("site")
        _type = video.get("type")
        key = video.get("key")

        if site == "YouTube" and _type == "Trailer" and key is not None:
            return f"https://www.youtube.com/watch?v={key}"

    return None
