"""MOE Archive integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    CONF_ACCOUNT_CODE,
    CONF_SOURCE_ENTRY_ID,
    DATABASE_FILENAME,
    DOMAIN,
    SOURCE_DOMAIN,
)
from .database import MoeArchiveDatabase

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    source_entry_id = entry.data[CONF_SOURCE_ENTRY_ID]
    account_code = entry.options.get(CONF_ACCOUNT_CODE, entry.data[CONF_ACCOUNT_CODE])
    source_entry = hass.config_entries.async_get_entry(source_entry_id)

    if source_entry is None or source_entry.domain != SOURCE_DOMAIN:
        _LOGGER.error("Selected source integration is no longer available")
        return False

    database = MoeArchiveDatabase(hass.config.path(DATABASE_FILENAME))
    await hass.async_add_executor_job(database.initialize)

    registry = er.async_get(hass)
    entity_ids = [
        entity.entity_id
        for entity in registry.entities.values()
        if entity.config_entry_id == source_entry_id
    ]

    hass.data[DOMAIN][entry.entry_id] = {
        "database": database,
        "account_code": account_code,
        "source_entry_id": source_entry_id,
        "entity_ids": entity_ids,
    }

    async def process_entity(entity_id: str) -> None:
        state = hass.states.get(entity_id)
        if state is None:
            return
        attrs = dict(state.attributes)
        if str(attrs.get("account_code", "")) != str(account_code):
            return

        if attrs.get("invoice_id"):
            await hass.async_add_executor_job(
                database.save_invoice, account_code, attrs
            )
        elif attrs.get("paid_at") and attrs.get("amount") is not None:
            await hass.async_add_executor_job(
                database.save_payment, account_code, attrs
            )
        elif attrs.get("meter_code") and attrs.get("zone_t1_last_indication") is not None:
            invoice_state = next(
                (
                    candidate for candidate in hass.states.async_all()
                    if candidate.attributes.get("account_code") == account_code
                    and candidate.attributes.get("invoice_id")
                ),
                None,
            )
            period = (
                invoice_state.attributes.get("period")
                if invoice_state is not None else None
            )
            await hass.async_add_executor_job(
                database.save_meter_reading, account_code, attrs, period
            )

    async def handle_state_change(event: Event) -> None:
        entity_id = event.data.get("entity_id")
        if entity_id in entity_ids:
            await process_entity(entity_id)

    for entity_id in entity_ids:
        await process_entity(entity_id)

    unsubscribe = async_track_state_change_event(
        hass, entity_ids, handle_state_change
    )
    hass.data[DOMAIN][entry.entry_id]["unsubscribe"] = unsubscribe

    _LOGGER.info(
        "MOE Archive linked to %s for account %s; SQLite: %s",
        source_entry.title,
        account_code,
        database.path,
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data.get(DOMAIN, {}).pop(entry.entry_id, {})
    unsubscribe = data.get("unsubscribe")
    if unsubscribe:
        unsubscribe()
    return True
