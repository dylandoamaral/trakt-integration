"""Client of the TMDB API."""

from typing import Any

import aiohttp

from ..const import TMDB_HOST, TMDB_TOKEN


async def get_media_data(
    kind: str, prefix: str, tmdb_id: int | None, language: str
) -> dict[str, Any]:
    """
    Get information from TMDB about a kind of media.

    :param kind: The kind of media
    :param prefix: The route prefix
    :param tmdb_id: The ID of the media
    :param language: The favorite language of the user
    """
    url = (
        f"{TMDB_HOST}/3/{kind}/{tmdb_id}{prefix}"
        f"?api_key={TMDB_TOKEN}&language={language}"
    )
    async with aiohttp.request("GET", url) as response:
        data: dict[str, Any] = await response.json()
        return data


async def get_movie_data(tmdb_id: int | None, language: str) -> dict[str, Any]:
    """
    Get information from TMDB about a movie.

    :param tmdb_id: The ID of the movie
    :param language: The favorite language of the user
    """
    return await get_media_data("movie", "", tmdb_id, language)


async def get_show_data(tmdb_id: int | None, language: str) -> dict[str, Any]:
    """
    Get information from TMDB about a show.

    :param tmdb_id: The ID of the show
    :param language: The favorite language of the user
    """
    return await get_media_data("tv", "", tmdb_id, language)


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


async def get_movie_trailer(tmdb_id: int | None, language: str) -> str | None:
    """
    Get trailer url from TMDB about a movie.

    :param tmdb_id: The ID of the movie
    :param language: The favorite language of the user
    """
    data = await get_media_data("movie", "/videos", tmdb_id, language)
    return _extract_trailer_from_data(data)


async def get_show_trailer(tmdb_id: int | None, language: str) -> str | None:
    """
    Get trailer url from TMDB about a show.

    :param tmdb_id: The ID of the show
    :param language: The favorite language of the user
    """
    data = await get_media_data("tv", "/videos", tmdb_id, language)
    return _extract_trailer_from_data(data)
