"""Diagnostics to join to the issues."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_CLIENT_ID, CONF_CLIENT_SECRET, CONF_TOKEN
from homeassistant.core import HomeAssistant

from .coordinator import TraktConfigEntry

TO_REDACT = {CONF_CLIENT_ID, CONF_CLIENT_SECRET, CONF_TOKEN}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TraktConfigEntry
) -> dict[str, Any]:
    """Return the state of an account, without what the user watches."""
    coordinator = entry.runtime_data
    last_exception = coordinator.last_exception

    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "configuration": coordinator.configuration.conf,
        "last_update_success": coordinator.last_update_success,
        "last_exception": str(last_exception) if last_exception else None,
        "rate_limited_until": coordinator.client.state.rate_limited_until,
        "cached_answers": len(coordinator.client.cache),
        "medias": {
            source: {identifier: len(items) for identifier, items in medias.items()}
            for source, medias in coordinator.data.medias.items()
        },
        "stats": sorted(coordinator.data.stats),
    }
