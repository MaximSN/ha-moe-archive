"""WebSocket API for the MOE Archive panel."""

from __future__ import annotations

from datetime import date

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .const import DOMAIN


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/dashboard",
})
@websocket_api.async_response
async def websocket_dashboard(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return dashboard data for all configured archive entries."""
    result = []
    for entry_id, data in hass.data.get(DOMAIN, {}).items():
        if entry_id == "panel_registered" or not isinstance(data, dict):
            continue
        database = data.get("database")
        if database is None:
            continue

        account_code = data["account_code"]
        live: dict[str, Any] = {}
        for entity_id in data.get("entity_ids", []):
            state = hass.states.get(entity_id)
            if state is None:
                continue
            attrs = state.attributes
            if str(attrs.get("account_code", "")) == str(account_code):
                meter_code = str(attrs.get("meter_code", ""))
                if meter_code in {"180307270", "180357814", "180357835", "180459285"}:
                    live.setdefault("meter_states", {})[meter_code] = dict(attrs)
                if attrs.get("address"):
                    live["address"] = attrs.get("address")
            if entity_id.endswith(f"_{account_code}_account"):
                live["balance"] = state.state
                live["address"] = attrs.get("address", live.get("address"))

        meter_states = live.get("meter_states", {})
        if len(meter_states) == 4:
            starts = [
                attrs.get("submit_period_start")
                for attrs in meter_states.values()
                if attrs.get("submit_period_start")
            ]
            ends = [
                attrs.get("submit_period_end")
                for attrs in meter_states.values()
                if attrs.get("submit_period_end")
            ]
            period_start = max(starts) if starts else None
            period_end = min(ends) if ends else None
            live["submission_period_start"] = period_start
            live["submission_period_end"] = period_end
            try:
                in_period = bool(
                    period_start and period_end
                    and date.fromisoformat(period_start) <= date.today()
                    <= date.fromisoformat(period_end)
                )
            except ValueError:
                in_period = False
            live["reminder"] = in_period and any(
                attrs.get("zone_t1_today_indication") is None
                for attrs in meter_states.values()
            )
        else:
            live["reminder"] = False

        dashboard = await hass.async_add_executor_job(
            database.get_dashboard, account_code, live
        )
        result.append({
            "entry_id": entry_id,
            "title": data.get("title", f"Лицевой счёт {account_code}"),
            **dashboard,
        })

    connection.send_result(msg["id"], {"accounts": result})


def async_register_websocket(hass: HomeAssistant) -> None:
    """Register panel WebSocket commands."""
    websocket_api.async_register_command(hass, websocket_dashboard)
