"""Protocol-discovery services for IdealClima.

get_raw_state  → dati grezzi ricevuti dalla centralina (per trovare, ad es.,
                 dove sta la stagione nell'array "main").
send_command   → invia un comando arbitrario a /command e restituisce la
                 risposta del server (per verificare i formati non confermati).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .api import IdealClimaError
from .const import (
    ATTR_ACTION,
    ATTR_CONFIG_ENTRY_ID,
    ATTR_DEV_ID,
    ATTR_DEV_TYPE,
    ATTR_VALUES,
    DOMAIN,
    SERVICE_GET_RAW_STATE,
    SERVICE_SEND_COMMAND,
)

BASE_SCHEMA = {vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string}

SEND_COMMAND_SCHEMA = vol.Schema(
    {
        **BASE_SCHEMA,
        vol.Required(ATTR_DEV_TYPE): cv.string,
        vol.Required(ATTR_DEV_ID): vol.Coerce(int),
        vol.Required(ATTR_ACTION): cv.string,
        vol.Required(ATTR_VALUES): list,
    }
)


def _coordinator(hass: HomeAssistant, call: ServiceCall):
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED
    ]
    wanted = call.data.get(ATTR_CONFIG_ENTRY_ID)
    if wanted:
        entries = [e for e in entries if e.entry_id == wanted]
    if len(entries) != 1:
        raise ServiceValidationError(
            "Nessuna (o più di una) integrazione IdealClima caricata: "
            "specifica config_entry_id"
        )
    return entries[0].runtime_data


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    async def get_raw_state(call: ServiceCall) -> ServiceResponse:
        c = _coordinator(hass, call)
        return _jsonable(
            {
                "connected": c.connected,
                "last_data": c.last_data,
                "raw": c.raw,
                "state": c.state,
                "last_responses": list(c.client.last_responses),
            }
        )

    async def send_command(call: ServiceCall) -> ServiceResponse:
        c = _coordinator(hass, call)
        try:
            response = await c.client.send_command(
                call.data[ATTR_DEV_TYPE],
                call.data[ATTR_DEV_ID],
                call.data[ATTR_ACTION],
                call.data[ATTR_VALUES],
            )
        except IdealClimaError as exc:
            return {
                "ok": False,
                "error": str(exc),
                "response": _jsonable(getattr(exc, "response", None)),
            }
        return {"ok": True, "response": _jsonable(response)}

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_RAW_STATE,
        get_raw_state,
        schema=vol.Schema(BASE_SCHEMA),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_COMMAND,
        send_command,
        schema=SEND_COMMAND_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
