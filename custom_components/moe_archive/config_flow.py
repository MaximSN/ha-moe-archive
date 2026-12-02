"""Config flow for MOE Archive."""

from __future__ import annotations

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback

from .const import CONF_ACCOUNT_CODE, CONF_SOURCE_ENTRY_ID, DOMAIN, SOURCE_DOMAIN


class MoeArchiveConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up an archive linked to an existing Energosbyt integration."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Select the existing source integration."""
        entries = [
            entry for entry in self.hass.config_entries.async_entries(SOURCE_DOMAIN)
            if entry.state is config_entries.ConfigEntryState.LOADED
        ]
        if not entries:
            return self.async_abort(reason="source_not_found")

        if user_input is not None:
            self._source_entries = {entry.entry_id: entry for entry in entries}
            self._selected_source_id = user_input[CONF_SOURCE_ENTRY_ID]
            return await self.async_step_account()

        options = {entry.entry_id: entry.title for entry in entries}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_SOURCE_ENTRY_ID): vol.In(options),
            }),
        )

    async def async_step_account(self, user_input=None):
        """Select the account exposed by the chosen source integration."""
        source = self.hass.config_entries.async_get_entry(self._selected_source_id)
        if source is None:
            return self.async_abort(reason="source_not_found")

        configured_accounts = source.data.get("accounts", {})
        account_codes = list(configured_accounts) if isinstance(configured_accounts, dict) else []
        if not account_codes:
            account_codes = sorted({
                str(state.attributes.get("account_code"))
                for state in self.hass.states.async_all()
                if state.attributes.get("account_code")
                and self._entity_belongs_to_source(state.entity_id, source.entry_id)
            })

        account_codes = [str(code) for code in account_codes if code]
        if not account_codes:
            return self.async_abort(reason="account_not_found")

        if user_input is not None:
            account_code = user_input[CONF_ACCOUNT_CODE]
            await self.async_set_unique_id(f"{self._selected_source_id}_{account_code}")
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"Архив МосОблЕИРЦ — {account_code}",
                data={
                    CONF_SOURCE_ENTRY_ID: self._selected_source_id,
                    CONF_ACCOUNT_CODE: account_code,
                },
            )

        return self.async_show_form(
            step_id="account",
            data_schema=vol.Schema({
                vol.Required(CONF_ACCOUNT_CODE): vol.In(account_codes),
            }),
        )

    def _entity_belongs_to_source(self, entity_id: str, entry_id: str) -> bool:
        """Check entity registry ownership without relying on entity names."""
        from homeassistant.helpers import entity_registry as er

        registry = er.async_get(self.hass)
        entity = registry.async_get(entity_id)
        return entity is not None and entity.config_entry_id == entry_id

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return MoeArchiveOptionsFlow(config_entry)


class MoeArchiveOptionsFlow(config_entries.OptionsFlow):
    """Allow changing the selected source account."""

    def __init__(self, config_entry):
        self.config_entry = config_entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(
                    CONF_ACCOUNT_CODE,
                    default=self.config_entry.data[CONF_ACCOUNT_CODE],
                ): str,
            }),
        )
