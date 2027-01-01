"""In-memory cache of the Trakt and TMDB answers."""

import time
from typing import Any

CACHE_EXPIRATION = 480  # 8 minutes
LONG_CACHE_EXPIRATION = 3600  # 1 hour
TMDB_CACHE_EXPIRATION = 86400  # 1 day


class Cache:
    """Values stored with their insertion time."""

    def __init__(self) -> None:
        """Create an empty cache."""
        self._entries: dict[str, tuple[float, Any]] = {}

    def __len__(self) -> int:
        """Return the number of values, including the expired ones."""
        return len(self._entries)

    def insert(self, key: str, value: Any) -> None:
        """Store a value."""
        self._entries[key] = (time.time(), value)

    def retrieve(self, key: str, expiration: int = CACHE_EXPIRATION) -> Any | None:
        """Return a value if it exists and is younger than expiration, in seconds."""
        if key not in self._entries:
            return None

        inserted_at, value = self._entries[key]
        if time.time() - inserted_at > expiration:
            del self._entries[key]
            return None

        return value

    def prune(self, expiration: int = LONG_CACHE_EXPIRATION) -> None:
        """
        Remove the values too old to be retrieved.

        :param expiration: The longest expiration used with this cache, in seconds
        """
        oldest_time = time.time() - expiration
        self._entries = {
            key: entry
            for key, entry in self._entries.items()
            if entry[0] >= oldest_time
        }
