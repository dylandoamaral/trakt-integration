"""Refresh of the data of a Trakt account."""

import logging
from asyncio import timeout
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api.client import TraktClient
from .configuration import Configuration
from .data import TraktData
from .exception import TraktException
from .sources import fetch_data

LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(minutes=8)
UPDATE_TIMEOUT = 1800  # 30 minutes

# The first refresh blocks the setup, and Home Assistant waits at most 5 minutes for it
# when starting. Home Assistant retries the setup later, with what is already cached.
SETUP_TIMEOUT = 240  # 4 minutes

type TraktConfigEntry = ConfigEntry[TraktCoordinator]


class TraktCoordinator(DataUpdateCoordinator[TraktData]):
    """Fetch the data of every sensor of an account at once."""

    config_entry: TraktConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: TraktConfigEntry,
        client: TraktClient,
        configuration: Configuration,
    ) -> None:
        """Initialize the coordinator of an account."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name="trakt",
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.configuration = configuration

    async def _async_update_data(self) -> TraktData:
        """Fetch the data, keeping the previous one if it fails."""
        is_setup = self.data is None
        try:
            async with timeout(SETUP_TIMEOUT if is_setup else UPDATE_TIMEOUT):
                return await fetch_data(self.client, self.configuration)
        except TraktException as err:
            raise UpdateFailed(f"Communication error with Trakt API: {err}") from err
