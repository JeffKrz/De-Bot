"""Setup in the user interface: only the address is needed."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DebotClient, DebotError, clean_host
from .const import DOMAIN

try:
    import probatio as vol  # newer Home Assistant versions
except ImportError:
    import voluptuous as vol


class DebotConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the address and try it."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Set up a robot or change its address."""
        reconfigure = self.source == SOURCE_RECONFIGURE
        errors = {}
        if user_input is not None:
            host = clean_host(user_input[CONF_HOST])
            if not host:
                errors[CONF_HOST] = "invalid_host"
            else:
                self._async_abort_entries_match({CONF_HOST: host})
                try:
                    await DebotClient(async_get_clientsession(self.hass), host).state()
                except DebotError:
                    errors["base"] = "cannot_connect"
                else:
                    data = {CONF_HOST: host}
                    if reconfigure:
                        return self.async_update_reload_and_abort(
                            self._get_reconfigure_entry(), data=data
                        )
                    return self.async_create_entry(title="Deebot", data=data)
        old = self._get_reconfigure_entry().data if reconfigure else {}
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_HOST): str}), user_input or old
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address."""
        return await self.async_step_user(user_input)
