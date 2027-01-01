"""Base of the Trakt entities."""

from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import TraktCoordinator


class TraktEntity(CoordinatorEntity[TraktCoordinator]):
    """Entity updated at each refresh of a Trakt account."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: TraktCoordinator, description: EntityDescription
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{description.key}"

    @property
    def available(self) -> bool:
        """Keep displaying the previous data when Trakt is temporarily unreachable."""
        return self.coordinator.data is not None
