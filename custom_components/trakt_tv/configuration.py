"""Typed access to the YAML configuration, already validated by the schema."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Configuration:
    """Configuration shared by every Trakt account."""

    conf: dict[str, Any]

    @property
    def language(self) -> str:
        """Return the language of the information coming from TMDB."""
        language: str = self.conf.get("language", "en")
        return language

    @property
    def timezone(self) -> ZoneInfo:
        """Return the timezone used to know if a media is released."""
        timezone = self.conf.get("timezone") or datetime.now().astimezone().tzname()
        return ZoneInfo(timezone or "UTC")

    def source_exists(self, source: str) -> bool:
        """Return whether at least one sensor of this source is configured."""
        return source in self.conf.get("sensors", {})

    def get_options(self, source: str) -> dict[str, dict[str, Any]]:
        """Return the options of every sensor of a source, by identifier."""
        options = self.conf.get("sensors", {}).get(source, {})
        if source == "lists":
            return {list_["friendly_name"]: list_ for list_ in options}
        return dict(options)

    def is_stat_enabled(self, key: str) -> bool:
        """Return whether a sensor should be created for this stat."""
        stats = self.conf.get("sensors", {}).get("stats", [])
        return "all" in stats or key in stats
