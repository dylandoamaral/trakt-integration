from homeassistant.core import HomeAssistant

from custom_components.trakt_tv.diagnostics import async_get_config_entry_diagnostics

from .conftest import SetupAccount
from .fake_trakt import FakeTrakt, build_items


async def test_diagnostics_hide_the_credentials_and_the_medias(
    hass: HomeAssistant, trakt: FakeTrakt, setup_account: SetupAccount
) -> None:
    trakt.answers["sync/collection/movies"] = build_items("movie", 2)
    entry = await setup_account({"collection": {"movie": {}}})

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    assert diagnostics["medias"] == {"collection": {"movie": 2}}
    assert diagnostics["last_update_success"] is True
    assert diagnostics["configuration"]["timezone"] == "UTC"
    for secret in ("token_client", "'client'", "refresh'", "Title 1"):
        assert secret not in str(diagnostics)
