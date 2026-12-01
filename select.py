"""IdealClima season select (system-wide)."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import IdealClimaConfigEntry
from .const import COMMAND_CONFIRM_TIMEOUT, SEA_SUMMER, SEA_WINTER
from .entity import IdealClimaHubEntity

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

OPTION_TO_SEASON = {"estate": SEA_SUMMER, "inverno": SEA_WINTER}
SEASON_TO_OPTION = {v: k for k, v in OPTION_TO_SEASON.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IdealClimaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([IdealClimaSeasonSelect(entry.runtime_data)])


class IdealClimaSeasonSelect(IdealClimaHubEntity, SelectEntity):
    """Stagione dell'impianto (vale per tutte le zone)."""

    _attr_translation_key = "stagione"
    _attr_options = list(OPTION_TO_SEASON)
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.client.user_id}_season"

    @property
    def current_option(self) -> str | None:
        return SEASON_TO_OPTION.get(self.coordinator.state.get("season"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"lettura_confermata": self.coordinator.season_known}

    async def async_select_option(self, option: str) -> None:
        season = OPTION_TO_SEASON[option]
        if season != self.coordinator.state.get("season"):
            self.coordinator.awaiting_season_setpoints = True
        await self.coordinator.async_command(self.coordinator.client.set_season(season))
        if not self.coordinator.season_known:
            _LOGGER.warning(
                "IdealClima: comando stagione '%s' accettato dal server, ma la "
                "stagione non è ancora leggibile: verifica sull'app IdealClima",
                season,
            )
            return
        if not await self.coordinator.async_wait_for(
            lambda: self.coordinator.state.get("season") == season,
            COMMAND_CONFIRM_TIMEOUT,
        ):
            raise HomeAssistantError(
                f"Il server ha accettato il cambio stagione ma l'impianto non è "
                f"passato a '{option}'"
            )
        # Attende anche i setpoint della nuova stagione, così chi imposta una
        # temperatura subito dopo non riscrive quelli della stagione precedente.
        await self.coordinator.async_wait_fresh_setpoints(COMMAND_CONFIRM_TIMEOUT)
