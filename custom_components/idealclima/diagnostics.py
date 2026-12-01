"""Diagnostics for IdealClima (Impostazioni → Dispositivi → IdealClima → Scarica diagnostica)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import IdealClimaConfigEntry
from .const import CONF_HASH_ID, CONF_USER_ID, M_SEASON

TO_REDACT = {CONF_HASH_ID, CONF_USER_ID}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: IdealClimaConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "connected": coordinator.connected,
        "last_data": coordinator.last_data.isoformat() if coordinator.last_data else None,
        "season_index": M_SEASON,
        "state": coordinator.state,
        "raw": coordinator.raw,
        "last_responses": list(coordinator.client.last_responses),
    }
