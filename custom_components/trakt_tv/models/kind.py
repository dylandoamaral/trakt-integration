"""Kinds of medias that can be requested from Trakt."""

from dataclasses import dataclass
from enum import Enum

from .media import Media, Movie, Show


@dataclass(frozen=True)
class KindInformation:
    """How to request, parse and display a kind."""

    identifier: str
    name: str
    path: str
    model: type[Media]
    unit: str


class TraktKind(Enum):
    """Kinds available in the configuration."""

    SHOW = KindInformation("show", "Shows", "shows", Show, "shows")
    NEW_SHOW = KindInformation("new_show", "New Shows", "shows/new", Show, "shows")
    PREMIERE = KindInformation(
        "premiere", "Premieres", "shows/premieres", Show, "shows"
    )
    MOVIE = KindInformation("movie", "Movies", "movies", Movie, "movies")
    DVD = KindInformation("dvd", "DVD", "dvd", Movie, "dvd")
    NEXT_TO_WATCH_ALL = KindInformation("all", "All", "shows", Show, "shows")
    NEXT_TO_WATCH_AIRED = KindInformation(
        "only_aired", "Only Aired", "shows", Show, "shows"
    )
    NEXT_TO_WATCH_UPCOMING = KindInformation(
        "only_upcoming", "Only Upcoming", "shows", Show, "shows"
    )


UPCOMING_KINDS = [
    TraktKind.SHOW,
    TraktKind.NEW_SHOW,
    TraktKind.PREMIERE,
    TraktKind.MOVIE,
    TraktKind.DVD,
]

BASIC_KINDS = [
    TraktKind.SHOW,
    TraktKind.MOVIE,
]

NEXT_TO_WATCH_KINDS = [
    TraktKind.NEXT_TO_WATCH_ALL,
    TraktKind.NEXT_TO_WATCH_AIRED,
    TraktKind.NEXT_TO_WATCH_UPCOMING,
]
