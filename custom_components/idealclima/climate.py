"""IdealClima climate entities (one per zone)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import IdealClimaConfigEntry
from .const import (
    COMMAND_CONFIRM_TIMEOUT,
    MAX_HUMIDITY,
    MAX_TEMP,
    MIN_HUMIDITY,
    MIN_TEMP,
    SEA_SUMMER,
    SEA_WINTER,
    TEMP_STEP,
)
from .entity import IdealClimaZoneEntity, async_setup_zone_entities

PARALLEL_UPDATES = 1

_SEASON_MODE = {SEA_SUMMER: HVACMode.COOL, SEA_WINTER: HVACMode.HEAT}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IdealClimaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_setup_zone_entities(
        entry,
        async_add_entities,
        lambda coordinator, dev_id: [IdealClimaClimate(coordinator, dev_id)],
    )


class IdealClimaClimate(IdealClimaZoneEntity, ClimateEntity):
    """Termostato di una zona. La temperatura impostata è quella 'giorno'."""

    _attr_name = None  # usa il nome della zona
    _attr_translation_key = "zona"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = TEMP_STEP
    _attr_min_temp = MIN_TEMP
    _attr_max_temp = MAX_TEMP
    _attr_min_humidity = MIN_HUMIDITY
    _attr_max_humidity = MAX_HUMIDITY
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TARGET_HUMIDITY
    )
    # Le zone IdealClima non si spengono: un setpoint è sempre attivo.
    # "Spegnere" una zona = portare il setpoint a un valore che non chiama mai.

    def __init__(self, coordinator, dev_id: str) -> None:
        super().__init__(coordinator, dev_id)
        self._attr_unique_id = self._unique_base

    # ── state ────────────────────────────────────────────────────

    @property
    def _season(self) -> str | None:
        return self.coordinator.state.get("season")

    @property
    def hvac_modes(self) -> list[HVACMode]:
        return [_SEASON_MODE.get(self._season, HVACMode.AUTO)]

    @property
    def hvac_mode(self) -> HVACMode:
        return _SEASON_MODE.get(self._season, HVACMode.AUTO)

    @property
    def hvac_action(self) -> HVACAction | None:
        current = self.native_current_temperature
        target = self.native_target_temperature
        if current is None or target is None or self._season is None:
            return None  # non lo sappiamo: meglio non inventarlo
        if self._season == SEA_SUMMER:
            return HVACAction.COOLING if current > target else HVACAction.IDLE
        return HVACAction.HEATING if current < target else HVACAction.IDLE

    @property
    def native_current_temperature(self) -> float | None:
        return self.zone.get("current_temp")

    @property
    def current_humidity(self) -> float | None:
        return self.zone.get("humidity")

    @property
    def native_target_temperature(self) -> float | None:
        return self.zone.get("setpoint_day")

    @property
    def target_humidity(self) -> float | None:
        # in inverno la centralina non usa il setpoint umidità (vale 0)
        hum = self.zone.get("setpoint_hum")
        return hum if hum else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        z = self.zone
        return {
            "floor_temp": z.get("floor_temp"),
            "secondary_temp": z.get("secondary_temp"),
            "setpoint_day": z.get("setpoint_day"),
            "setpoint_night": z.get("setpoint_night"),
            "setpoint_hum": z.get("setpoint_hum"),
            "stagione": self._season or "sconosciuta",
            "flags": z.get("flags"),
        }

    # ── commands ─────────────────────────────────────────────────

    async def _send_setpoints(
        self,
        day: float | None = None,
        night: float | None = None,
        humidity: float | None = None,
    ) -> None:
        # Se è in corso un cambio stagione, attende i setpoint aggiornati per
        # non riscrivere quelli della stagione precedente.
        await self.coordinator.async_wait_fresh_setpoints(COMMAND_CONFIRM_TIMEOUT)
        z = self.zone
        day = day if day is not None else z.get("setpoint_day")
        night = night if night is not None else z.get("setpoint_night")
        humidity = humidity if humidity is not None else z.get("setpoint_hum")
        if humidity is None and self._season == SEA_WINTER:
            humidity = 0
        if day is None or night is None or humidity is None:
            raise HomeAssistantError(
                f"Setpoint attuali della zona {self.dev_id} non disponibili"
            )
        await self.coordinator.async_command(
            self.coordinator.client.set_setpoints(
                int(self.dev_id), float(day), float(night), int(humidity)
            )
        )
        self.coordinator.apply_optimistic(
            self.dev_id,
            setpoint_day=float(day),
            setpoint_night=float(night),
            setpoint_hum=int(humidity),
        )

    async def async_set_temperature(self, **kwargs: Any) -> None:
        if (temp := kwargs.get(ATTR_TEMPERATURE)) is None:
            return
        await self._send_setpoints(day=temp)

    async def async_set_humidity(self, humidity: int) -> None:
        await self._send_setpoints(humidity=humidity)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == self.hvac_mode:
            return
        raise HomeAssistantError(
            "Le zone IdealClima non si spengono e la stagione (caldo/freddo) vale "
            "per tutto l'impianto: usa l'entità 'Stagione' di IdealClima, oppure "
            "cambia il setpoint della zona"
        )
