"""MOE Archive integration entry point."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from homeassistant import config_entries
from homeassistant.components import panel_custom, persistent_notification
from homeassistant.components.http import StaticPathConfig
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
METER_CODES = {"180307270", "180357814", "180357835", "180459285"}
REMINDER_ID = "moe_archive_meter_reminder"


def _entity_suffix(entity_id: str, account_code: str, suffix: str) -> bool:
    return entity_id.endswith(f"_{account_code}_{suffix}")


def _source_entities(hass: HomeAssistant, source_entry_id: str) -> list[str]:
    registry = er.async_get(hass)
    return [
        item.entity_id
        for item in registry.entities.values()
        if item.config_entry_id == source_entry_id
    ]


def _belongs_to_account(
    hass: HomeAssistant, entity_id: str, account_code: str
) -> bool:
    state = hass.states.get(entity_id)
    if state and str(state.attributes.get("account_code", "")) == str(account_code):
        return True
    return any(
        _entity_suffix(entity_id, account_code, suffix)
        for suffix in ("account", "last_invoice", "last_payment")
    )


def _find_account_entity(
    hass: HomeAssistant, entity_ids: list[str], account_code: str
) -> str | None:
    for entity_id in entity_ids:
        if entity_id.startswith("sensor.") and _entity_suffix(
            entity_id, account_code, "account"
        ):
            return entity_id
    return None


def _find_invoice_state(
    hass: HomeAssistant, entity_ids: list[str], account_code: str
):
    for entity_id in entity_ids:
        if _entity_suffix(entity_id, account_code, "last_invoice"):
            state = hass.states.get(entity_id)
            if state and state.attributes.get("period"):
                return state
    return None


async def _refresh_reminder(
    hass: HomeAssistant, entity_ids: list[str], account_code: str
) -> None:
    meter_states = []
    for entity_id in entity_ids:
        state = hass.states.get(entity_id)
        if not state:
            continue
        attrs = state.attributes
        if (
            str(attrs.get("account_code", "")) == str(account_code)
            and str(attrs.get("meter_code", "")) in METER_CODES
        ):
            meter_states.append(state)

    if len({str(s.attributes.get("meter_code")) for s in meter_states}) != 4:
        return

    start_values = [s.attributes.get("submit_period_start") for s in meter_states if s.attributes.get("submit_period_start")]
    end_values = [s.attributes.get("submit_period_end") for s in meter_states if s.attributes.get("submit_period_end")]
    if not start_values or not end_values:
        await persistent_notification.async_dismiss(hass, REMINDER_ID)
        return

    try:
        start = date.fromisoformat(str(max(start_values)))
        end = date.fromisoformat(str(min(end_values)))
    except ValueError:
        return

    today = date.today()
    pending = any(s.attributes.get("zone_t1_today_indication") is None for s in meter_states)
    if start <= today <= end and pending:
        await persistent_notification.async_create(
            hass,
            "Не забудь отправить показания",
            title="МосОблЕИРЦ",
            notification_id=REMINDER_ID,
        )
    else:
        await persistent_notification.async_dismiss(hass, REMINDER_ID)


async def _archive_entity(
    hass: HomeAssistant,
    database: MoeArchiveDatabase,
    entity_ids: list[str],
    account_code: str,
    entity_id: str,
) -> None:
    state = hass.states.get(entity_id)
    if state is None or not _belongs_to_account(hass, entity_id, account_code):
        return

    attrs = dict(state.attributes)
    if attrs.get("invoice_id"):
        await hass.async_add_executor_job(database.save_invoice, account_code, attrs)
        return

    if attrs.get("paid_at") and attrs.get("amount") is not None:
        await hass.async_add_executor_job(database.save_payment, account_code, attrs)
        return

    if attrs.get("meter_code") and attrs.get("zone_t1_last_indication") is not None:
        invoice_state = _find_invoice_state(hass, entity_ids, account_code)
        period = invoice_state.attributes.get("period") if invoice_state else None
        await hass.async_add_executor_job(
            database.save_meter_reading, account_code, attrs, period
        )


async def _request_history(
    hass: HomeAssistant, account_entity_id: str | None
) -> None:
    if not account_entity_id:
        _LOGGER.warning("MOE Archive: source account entity was not found; history backfill skipped")
        return

    end = datetime.now().astimezone()
    start = end - timedelta(days=365 * 3)
    for service in ("get_invoices", "get_payments"):
        if not hass.services.has_service(SOURCE_DOMAIN, service):
            continue
        try:
            await hass.services.async_call(
                SOURCE_DOMAIN,
                service,
                {
                    "entity_id": account_entity_id,
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                },
                blocking=False,
            )
        except Exception:
            _LOGGER.exception("MOE Archive: failed to request historical %s", service)


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    hass.data.setdefault(DOMAIN, {})
    from .websocket import async_register_websocket

    async_register_websocket(hass)
    return True


async def _async_register_panel(hass: HomeAssistant) -> None:
    if hass.data[DOMAIN].get("panel_registered"):
        return

    frontend_path = Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths([
        StaticPathConfig(
            f"/{DOMAIN}_static",
            str(frontend_path),
            cache_headers=False,
        )
    ])
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name="moe-archive-panel",
        frontend_url_path="moe-archive",
        sidebar_title="МосОблЕИРЦ",
        sidebar_icon="mdi:chart-box",
        module_url=f"/{DOMAIN}_static/moe-archive-panel.js",
        embed_iframe=False,
        require_admin=False,
    )
    hass.data[DOMAIN]["panel_registered"] = True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    source_entry_id = entry.data[CONF_SOURCE_ENTRY_ID]
    account_code = str(entry.data[CONF_ACCOUNT_CODE])
    source_entry = hass.config_entries.async_get_entry(source_entry_id)

    if source_entry is None or source_entry.domain != SOURCE_DOMAIN:
        _LOGGER.error("Selected source integration is no longer available")
        return False

    await _async_register_panel(hass)

    database = MoeArchiveDatabase(hass.config.path(DATABASE_FILENAME))
    await hass.async_add_executor_job(database.initialize)

    entity_ids = _source_entities(hass, source_entry_id)
    account_entity_id = _find_account_entity(hass, entity_ids, account_code)
    data = {
        "database": database,
        "account_code": account_code,
        "source_entry_id": source_entry_id,
        "entity_ids": entity_ids,
        "title": entry.title,
    }
    hass.data[DOMAIN][entry.entry_id] = data

    async def process_entity(entity_id: str) -> None:
        await _archive_entity(
            hass, database, entity_ids, account_code, entity_id
        )
        await _refresh_reminder(hass, entity_ids, account_code)

    async def handle_state_change(event: Event) -> None:
        entity_id = event.data.get("entity_id")
        if entity_id in entity_ids:
            await process_entity(entity_id)

    async def handle_history(event: Event) -> None:
        event_data = event.data
        if str(event_data.get("account_code", "")) != account_code:
            return
        results = event_data.get("result") or []
        if not isinstance(results, list):
            return
        for attrs in results:
            if not isinstance(attrs, dict):
                continue
            if event.event_type.endswith("_get_invoices"):
                await hass.async_add_executor_job(
                    database.save_invoice, account_code, attrs
                )
            elif event.event_type.endswith("_get_payments"):
                await hass.async_add_executor_job(
                    database.save_payment, account_code, attrs
                )

    unsubscribe_state = async_track_state_change_event(
        hass, entity_ids, handle_state_change
    )
    unsubscribe_invoices = hass.bus.async_listen(
        f"{SOURCE_DOMAIN}_get_invoices", handle_history
    )
    unsubscribe_payments = hass.bus.async_listen(
        f"{SOURCE_DOMAIN}_get_payments", handle_history
    )
    data["unsubscribers"] = [
        unsubscribe_state, unsubscribe_invoices, unsubscribe_payments
    ]

    for entity_id in entity_ids:
        await process_entity(entity_id)

    await _request_history(hass, account_entity_id)
    _LOGGER.info(
        "MOE Archive linked to %s for account %s; SQLite: %s",
        source_entry.title,
        account_code,
        database.path,
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data.get(DOMAIN, {}).pop(entry.entry_id, {})
    for unsubscribe in data.get("unsubscribers", []):
        unsubscribe()
    if not any(key != "panel_registered" for key in hass.data.get(DOMAIN, {})):
        await persistent_notification.async_dismiss(hass, REMINDER_ID)
    return True
