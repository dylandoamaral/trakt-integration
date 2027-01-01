"""Sensors displaying medias and statistics."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .configuration import Configuration
from .coordinator import TraktConfigEntry, TraktCoordinator
from .entity import TraktEntity
from .models.kind import BASIC_KINDS, NEXT_TO_WATCH_KINDS, UPCOMING_KINDS, TraktKind
from .models.media import FIRST_ITEM, sort_medias

# The coordinator already fetches the data of every sensor at once
PARALLEL_UPDATES = 0

STATS_UNITS = [
    "ratings",
    "minutes",
    "comments",
    "friends",
    "followers",
    "following",
    "episodes",
    "movies",
    "shows",
    "seasons",
]


@dataclass(frozen=True)
class SourceInformation:
    """How to display the sensors of a source."""

    name: str
    kinds: list[TraktKind]
    icon: str
    show_icon: str | None = None
    """Icon of the shows, if different from the other kinds."""


SOURCES = {
    "upcoming": SourceInformation("Trakt Upcoming", UPCOMING_KINDS, "mdi:calendar"),
    "all_upcoming": SourceInformation(
        "Trakt All Upcoming", UPCOMING_KINDS, "mdi:calendar"
    ),
    "recommendation": SourceInformation(
        "Trakt Recommendation", BASIC_KINDS, "mdi:movie"
    ),
    "anticipated": SourceInformation(
        "Trakt Anticipated", BASIC_KINDS, "mdi:movie", "mdi:television"
    ),
    "next_to_watch": SourceInformation(
        "Trakt Next To Watch", NEXT_TO_WATCH_KINDS, "mdi:calendar"
    ),
    "watchlist": SourceInformation(
        "Trakt Watchlist", BASIC_KINDS, "mdi:movie", "mdi:television"
    ),
    "collection": SourceInformation(
        "Trakt Collection", BASIC_KINDS, "mdi:movie", "mdi:television"
    ),
}


@dataclass(frozen=True, kw_only=True)
class TraktMediasSensorDescription(SensorEntityDescription):
    """Description of a sensor displaying medias."""

    source: str
    identifier: str
    settings: dict[str, Any]
    """Options of the sensor in the YAML configuration."""


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TraktConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the sensors of an account."""
    coordinator = entry.runtime_data
    configuration = coordinator.configuration

    async_add_entities(
        TraktMediasSensor(coordinator, description)
        for description in [
            *_describe_medias_sensors(configuration),
            *_describe_lists_sensors(configuration),
        ]
    )
    async_add_entities(
        TraktStatSensor(coordinator, key)
        for key, value in coordinator.data.stats.items()
        # Some stats are not a valid state (e.g. rating distribution dict)
        if not isinstance(value, dict) and configuration.is_stat_enabled(key)
    )


def _describe_medias_sensors(
    configuration: Configuration,
) -> Iterator[TraktMediasSensorDescription]:
    """Describe the configured sensors, except the lists."""
    for source, information in SOURCES.items():
        options = configuration.get_options(source)
        for kind in information.kinds:
            identifier = kind.value.identifier
            if identifier not in options:
                continue

            # These prefixes are part of the unique ids, so they can't be changed
            prefix = identifier if source == "next_to_watch" else source
            icon = information.icon
            if kind == TraktKind.SHOW and information.show_icon:
                icon = information.show_icon

            yield TraktMediasSensorDescription(
                key=f"{prefix}_{identifier}",
                name=f"{information.name} {kind.value.name}",
                icon=icon,
                native_unit_of_measurement=kind.value.unit,
                source=source,
                identifier=identifier,
                settings=options[identifier],
            )


def _describe_lists_sensors(
    configuration: Configuration,
) -> Iterator[TraktMediasSensorDescription]:
    """Describe the sensors of the configured lists."""
    for name, options in configuration.get_options("lists").items():
        yield TraktMediasSensorDescription(
            key=f"lists_lists_{name.replace(' ', '_').lower()}",
            name=f"Trakt List {name}",
            icon="mdi:view-list",
            native_unit_of_measurement="medias",
            source="lists",
            identifier=name,
            settings=options,
        )


class TraktMediasSensor(TraktEntity, SensorEntity):
    """Sensor displaying medias in the upcoming media card."""

    entity_description: TraktMediasSensorDescription

    def __init__(
        self, coordinator: TraktCoordinator, description: TraktMediasSensorDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description)

    @property
    def medias(self) -> list[dict[str, Any]]:
        """Return the medias to display, preceded by the template of the card."""
        description = self.entity_description
        settings = description.settings
        medias = self.coordinator.data.medias.get(description.source, {}).get(
            description.identifier
        )
        if medias is None:
            return []

        # The collection keeps the order of Trakt
        if description.source != "collection":
            medias = sort_medias(
                medias,
                settings.get("sort_by", "released"),
                settings.get("sort_order", "asc"),
            )

        displayed_medias = medias[: settings["max_medias"]]
        return [FIRST_ITEM, *(media.to_homeassistant() for media in displayed_medias)]

    @property
    def native_value(self) -> int:
        """Return the number of medias, without the template."""
        return max(len(self.medias) - 1, 0)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the data read by the upcoming media card."""
        return {"data": self.medias}


class TraktStatSensor(TraktEntity, SensorEntity):
    """Sensor displaying a statistic of the user."""

    def __init__(self, coordinator: TraktCoordinator, key: str) -> None:
        """Initialize the sensor."""
        super().__init__(
            coordinator,
            SensorEntityDescription(
                key=f"stats_{key}",
                name=f"Trakt Stats {key.replace('_', ' ').title()}",
                icon="mdi:chart-line",
                native_unit_of_measurement=next(
                    (unit for unit in STATS_UNITS if unit in key), None
                ),
            ),
        )
        self.stat = key

    @property
    def native_value(self) -> int | float | None:
        """Return the value of the statistic."""
        value: int | float | None = self.coordinator.data.stats.get(self.stat)
        return value
