"""Config flow for MOE Archive."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_NAME

from .const import CONF_ACCOUNT_CODE, DOMAIN


class MoeArchiveConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for MOE Archive."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Set up the account to archive."""
        errors = {}

        if user_input is not None:
            account_code = user_input[CONF_ACCOUNT_CODE].strip()

            if not account_code:
                errors[CONF_ACCOUNT_CODE] = "required"
            else:
                await self.async_set_unique_id(account_code)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"MOE Archive {account_code}",
                    data={CONF_ACCOUNT_CODE: account_code},
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_ACCOUNT_CODE): str,
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )
