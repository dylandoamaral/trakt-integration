"""Medias displayed by the sensors."""

from abc import ABC, abstractmethod
from asyncio import gather
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Self

from ..api.tmdb import TmdbClient
from ..utils import parse_utc_date

# Template read by the upcoming media card, expected before the medias
FIRST_ITEM = {
    "title_default": "$title",
    "line1_default": "$episode",
    "line2_default": "$release",
    "line3_default": "$rating - $runtime",
    "line4_default": "$number - $studio",
    "icon": "mdi:arrow-down-bold",
}

TMDB_IMAGES = "https://image.tmdb.org/t/p/w500"

# Release date of the medias without any, with a timezone to be comparable with others
UNKNOWN_RELEASE_DATE = datetime.min.replace(tzinfo=UTC)

# Sort options that are named differently from the media attribute they rely on
SORT_BY_ATTRIBUTES = {
    "added": "listed_at",
    "title": "name",
    # Known without requesting TMDB, unlike the rating displayed by default
    "rating": "rating_trakt",
}


@dataclass
class Identifiers:
    """Identifiers of a media on several websites."""

    trakt: int | None
    slug: str | None
    tvdb: int | None
    imdb: str | None
    tmdb: int | None

    @classmethod
    def from_trakt(cls, data: dict[str, Any]) -> Self:
        """Create identifiers from trakt api by providing the base root of the ids."""
        ids = data["ids"]

        return cls(
            trakt=int(ids["trakt"]) if ids.get("trakt") else None,
            slug=ids.get("slug"),
            tvdb=int(ids["tvdb"]) if ids.get("tvdb") else None,
            imdb=ids.get("imdb"),
            tmdb=int(ids["tmdb"]) if ids.get("tmdb") else None,
        )


@dataclass
class Media(ABC):
    """What movies and shows have in common."""

    name: str
    ids: Identifiers
    genres: list[str] = field(default_factory=list)
    trailer: str | None = None
    summary: str | None = None
    poster: str | None = None
    fanart: str | None = None
    rating: float | None = None
    rating_trakt: float | None = None
    runtime: int | None = None
    studio: str | None = None
    released: datetime | None = None  # Always set by get_more_information
    rank: int | None = None
    listed_at: datetime | None = None

    @classmethod
    @abstractmethod
    def from_trakt(cls, data: dict[str, Any]) -> Self:
        """Create a model from trakt api."""

    @abstractmethod
    async def get_more_information(self, tmdb: TmdbClient, language: str) -> None:
        """
        Complete the media with the information of TMDB.

        :param tmdb: The client of TMDB
        :param language: The favorite language of the user
        """

    @abstractmethod
    def to_homeassistant(self) -> dict[str, Any]:
        """Convert the media to the format of the upcoming media card."""

    def _add_tmdb_information(self, data: dict[str, Any], trailer: str | None) -> None:
        """Add the information that TMDB returns for both movies and shows."""
        # TMDB returns the title of the shows in "name"
        if title := data.get("title") or data.get("name"):
            self.name = title
        if trailer:
            self.trailer = trailer
        if summary := data.get("overview"):
            self.summary = summary
        if poster := data.get("poster_path"):
            self.poster = f"{TMDB_IMAGES}{poster}"
        if fanart := data.get("backdrop_path"):
            self.fanart = f"{TMDB_IMAGES}{fanart}"
        if genres := data.get("genres"):
            self.genres = [genre["name"] for genre in genres]
        if vote_average := data.get("vote_average"):
            self.rating = vote_average

    def _common_information(self) -> dict[str, Any]:
        """Return the information displayed for both movies and shows."""
        # Medias are completed by get_more_information before being displayed
        assert self.released is not None
        information = {
            "title": self.name,
            "poster": self.poster,
            "fanart": self.fanart,
            "genres": self.genres,
            "rating": self.rating,
            "rating_trakt": self.rating_trakt,
            "studio": self.studio,
            "trailer": self.trailer,
            "summary": self.summary,
        }

        return {
            **{key: value for key, value in information.items() if value is not None},
            "release": "$day, $date $time",
            "airdate": self.released.replace(tzinfo=None).isoformat() + "Z",
            "ids": asdict(self.ids),
        }


@dataclass
class Movie(Media):
    """A movie."""

    @classmethod
    def from_trakt(cls, data: dict[str, Any]) -> Self:
        """Create a Movie from trakt api."""
        movie = data if data.get("title") else data["movie"]

        return cls(
            name=movie["title"],
            released=parse_utc_date(data.get("released")),
            ids=Identifiers.from_trakt(movie),
            rank=data.get("rank"),
            listed_at=parse_utc_date(data.get("listed_at")),
            rating_trakt=movie.get("rating"),
        )

    async def get_more_information(self, tmdb: TmdbClient, language: str) -> None:
        """Complete the movie with the information of TMDB."""
        data, trailer = await gather(
            tmdb.get_movie_data(self.ids.tmdb, language),
            tmdb.get_movie_trailer(self.ids.tmdb, language),
        )
        self._add_tmdb_information(data, trailer)

        if runtime := data.get("runtime"):
            self.runtime = runtime
        if production_companies := data.get("production_companies"):
            self.studio = production_companies[0].get("name")
        if not self.released:
            self.released = (
                parse_utc_date(data.get("release_date")) or UNKNOWN_RELEASE_DATE
            )

    def to_homeassistant(self) -> dict[str, Any]:
        """Convert the movie to the format of the upcoming media card."""
        information = {**self._common_information(), "runtime": self.runtime}

        if self.ids.slug is not None:
            information["deep_link"] = f"https://trakt.tv/movies/{self.ids.slug}"

        return information


@dataclass
class Episode:
    """An episode of a show."""

    number: int
    season: int
    title: str
    ids: Identifiers

    @classmethod
    def from_trakt(cls, data: dict[str, Any]) -> Self:
        """Create an Episode from trakt api."""
        return cls(
            number=data["number"],
            season=data["season"],
            title=data["title"],
            ids=Identifiers.from_trakt(data),
        )


@dataclass
class Show(Media):
    """A show, with the episode to display if there is one."""

    episode: Episode | None = None
    last_activity_date: datetime | None = None

    @classmethod
    def from_trakt(cls, data: dict[str, Any]) -> Self:
        """Create a Show from trakt api."""
        show = data if data.get("title") else data["show"]

        return cls(
            name=show["title"],
            ids=Identifiers.from_trakt(show),
            released=parse_utc_date(data.get("first_aired")),
            episode=Episode.from_trakt(data["episode"])
            if data.get("episode")
            else None,
            rank=data.get("rank"),
            listed_at=parse_utc_date(data.get("listed_at")),
            runtime=show.get("runtime"),
            rating_trakt=show.get("rating"),
            last_activity_date=parse_utc_date(data.get("last_watched_at")),
        )

    async def get_more_information(self, tmdb: TmdbClient, language: str) -> None:
        """Complete the show with the information of TMDB."""
        data, trailer = await gather(
            tmdb.get_show_data(self.ids.tmdb, language),
            tmdb.get_show_trailer(self.ids.tmdb, language),
        )
        self._add_tmdb_information(data, trailer)

        if networks := data.get("networks"):
            self.studio = networks[0].get("name")
        if not self.released:
            self.released = (
                parse_utc_date(data.get("first_air_date")) or UNKNOWN_RELEASE_DATE
            )

    def to_homeassistant(self) -> dict[str, Any]:
        """Convert the show to the format of the upcoming media card."""
        information = self._common_information()
        deep_link = f"https://trakt.tv/shows/{self.ids.slug}"

        if self.episode:
            season = f"{self.episode.season:02}"
            number = f"{self.episode.number:02}"
            deep_link = f"{deep_link}/seasons/{season}/episodes/{number}"
            information["episode"] = self.episode.title
            information["number"] = f"S{season}E{number}"

        if self.ids.slug is not None:
            information["deep_link"] = deep_link

        return information


# Model to use for each type of item found in a list
MODELS: dict[str, type[Media]] = {"show": Show, "episode": Show, "movie": Movie}


def sort_medias(
    medias: Iterable[Media], sort_by: str = "released", sort_order: str = "asc"
) -> list[Media]:
    """
    Sort the medias, keeping the ones without a value to sort on at the end.

    :param medias: The medias to sort
    :param sort_by: The sort option selected by the user
    :param sort_order: Either "asc" or "desc"
    :return: The sorted list of medias
    """
    attribute = SORT_BY_ATTRIBUTES.get(sort_by, sort_by)

    def sort_key(media: Media) -> Any:
        value = getattr(media, attribute)
        return value.casefold() if isinstance(value, str) else value

    medias = list(medias)
    sortable = [media for media in medias if getattr(media, attribute) is not None]
    unsortable = [media for media in medias if getattr(media, attribute) is None]

    return sorted(sortable, key=sort_key, reverse=sort_order == "desc") + unsortable


async def complete_medias(
    medias: Iterable[Media], tmdb: TmdbClient, language: str
) -> None:
    """Complete every media with the information of TMDB."""
    await gather(*(media.get_more_information(tmdb, language) for media in medias))
