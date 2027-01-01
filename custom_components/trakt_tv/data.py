"""Data shared between the modules of the integration."""

from dataclasses import dataclass, field
from typing import Any

from homeassistant.util.hass_dict import HassKey

from .api.client import ClientState
from .configuration import Configuration
from .const import DOMAIN
from .models.media import Media


@dataclass
class TraktDomainData:
    """What is kept in Home Assistant, whether the accounts are set up or not."""

    configuration: Configuration
    client_states: dict[str, ClientState] = field(default_factory=dict)


@dataclass
class TraktData:
    """What is fetched at every refresh of an account."""

    medias: dict[str, dict[str, list[Media]]]
    """Medias by source, then by identifier."""

    stats: dict[str, Any]


DATA_TRAKT: HassKey[TraktDomainData] = HassKey(DOMAIN)
