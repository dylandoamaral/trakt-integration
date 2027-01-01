"""The Trakt integration."""

from homeassistant.const import CONF_CLIENT_ID, CONF_CLIENT_SECRET, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.config_entry_oauth2_flow import (
    OAuth2Session,
    async_get_config_entry_implementation,
)
from homeassistant.helpers.typing import ConfigType

from .api.client import ClientState, TraktClient
from .config_flow import OAuth2FlowHandler
from .configuration import Configuration
from .const import DOMAIN
from .coordinator import TraktConfigEntry, TraktCoordinator
from .data import DATA_TRAKT, TraktDomainData
from .oauth import build_implementation
from .schema import configuration_schema

CONFIG_SCHEMA = configuration_schema
PLATFORMS = [Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Read the sensors to create from the YAML configuration."""
    configuration = Configuration(CONFIG_SCHEMA(config).get(DOMAIN, {}))
    hass.data[DATA_TRAKT] = TraktDomainData(configuration)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: TraktConfigEntry) -> bool:
    """Set up a Trakt account from a config entry."""
    client_id = entry.data[CONF_CLIENT_ID]
    OAuth2FlowHandler.async_register_implementation(
        hass,
        build_implementation(hass, client_id, entry.data.get(CONF_CLIENT_SECRET)),
    )
    implementation = await async_get_config_entry_implementation(hass, entry)

    domain_data = hass.data[DATA_TRAKT]
    client = TraktClient(
        async_get_clientsession(hass),
        OAuth2Session(hass, entry, implementation),
        client_id,
        domain_data.client_states.setdefault(entry.entry_id, ClientState()),
    )
    coordinator = TraktCoordinator(hass, entry, client, domain_data.configuration)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TraktConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: TraktConfigEntry) -> None:
    """Forget the cached answers of a removed account."""
    if domain_data := hass.data.get(DATA_TRAKT):
        domain_data.client_states.pop(entry.entry_id, None)
