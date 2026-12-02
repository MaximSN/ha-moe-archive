"""MOE Archive integration setup."""

from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry

from .const import CONF_ACCOUNT_CODE, DATABASE_FILENAME, DOMAIN
from .database import MoeArchiveDatabase

_LOGGER = logging.getLogger(__name__)

type MoeArchiveConfigEntry = ConfigEntry


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the integration."""
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: MoeArchiveConfigEntry
) -> bool:
    """Set up MOE Archive from a config entry."""
    account_code = entry.data[CONF_ACCOUNT_CODE]
    database = MoeArchiveDatabase(hass.config.path(DATABASE_FILENAME))

    await hass.async_add_executor_job(database.initialize)

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "account_code": account_code,
        "database": database,
    }

    _LOGGER.info(
        "MOE Archive initialized for account %s; database: %s",
        account_code,
        database.path,
    )
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: MoeArchiveConfigEntry
) -> bool:
    """Unload the integration without deleting the archive."""
    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return True
