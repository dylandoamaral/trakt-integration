"""Config flow for Trakt."""

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlowResult
from homeassistant.const import CONF_CLIENT_ID, CONF_CLIENT_SECRET
from homeassistant.helpers.config_entry_oauth2_flow import AbstractOAuth2FlowHandler

from .const import DOMAIN
from .oauth import build_implementation


class OAuth2FlowHandler(AbstractOAuth2FlowHandler, domain=DOMAIN):
    """Config flow to handle Trakt OAuth2 authentication."""

    VERSION = 1
    DOMAIN = DOMAIN
    CONNECTION_CLASS = config_entries.CONN_CLASS_CLOUD_POLL

    @property
    def logger(self) -> logging.Logger:
        """Return logger."""
        return logging.getLogger(__name__)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a flow started by a user."""
        if user_input:
            self.user_input = user_input
            await self.async_set_unique_id(user_input[CONF_CLIENT_ID])
            self._abort_if_unique_id_configured()

            OAuth2FlowHandler.async_register_implementation(
                self.hass,
                build_implementation(
                    self.hass,
                    user_input[CONF_CLIENT_ID],
                    user_input.get(CONF_CLIENT_SECRET),
                ),
            )

            return await self.async_step_pick_implementation()

        # Home Assistant replaces voluptuous by probatio, which has the same API, but
        # older versions only have voluptuous.
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(  # type: ignore[arg-type]
                {
                    vol.Required(CONF_CLIENT_ID): str,
                    vol.Optional(CONF_CLIENT_SECRET): str,
                }
            ),
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle a sign-in rejected by Trakt."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask the user to sign in again with the application of the existing entry."""
        if user_input is None:
            return self.async_show_form(step_id="reauth_confirm")

        entry = self._get_reauth_entry()
        OAuth2FlowHandler.async_register_implementation(
            self.hass,
            build_implementation(
                self.hass,
                entry.data[CONF_CLIENT_ID],
                entry.data.get(CONF_CLIENT_SECRET),
            ),
        )
        return await self.async_step_pick_implementation()

    async def async_oauth_create_entry(self, data: dict[str, Any]) -> ConfigFlowResult:
        """
        Create an entry for the flow, or update the existing one when signing in again.

        Ok to override if you want to fetch extra info or even add another step.
        """
        if self.source == SOURCE_REAUTH:
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data_updates=data
            )

        augmented_data = {**data, **self.user_input}
        return self.async_create_entry(title="Trakt", data=augmented_data)
