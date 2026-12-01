"""IdealClima (Integra Link) — Home Assistant integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, FIRST_DATA_TIMEOUT, PLATFORMS
from .coordinator import IdealClimaCoordinator
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type IdealClimaConfigEntry = ConfigEntry[IdealClimaCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register integration-wide services."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: IdealClimaConfigEntry) -> bool:
    session = async_get_clientsession(hass, verify_ssl=False)
    coordinator = IdealClimaCoordinator(hass, entry, session)
    await coordinator.async_start()

    if not await coordinator.async_wait_first_data(FIRST_DATA_TIMEOUT):
        if coordinator.last_data is None:
            await coordinator.async_stop()
            raise ConfigEntryNotReady(
                "Nessun dato ricevuto dal server IdealClima: riprovo più tardi"
            )
        # Il server risponde ma non ha (ancora) inviato zone: carichiamo
        # comunque, le zone verranno aggiunte appena compaiono.
        _LOGGER.warning("IdealClima: nessuna zona ricevuta, in attesa di dati")

    entry.runtime_data = coordinator
    entry.async_on_unload(coordinator.async_stop)

    # Il dispositivo "centralina" deve esistere prima delle zone (via_device).
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, coordinator.client.user_id)},
        name="IdealClima",
        manufacturer="IdealClima",
        model="Integra Link",
        serial_number=coordinator.client.user_id,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: IdealClimaConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
