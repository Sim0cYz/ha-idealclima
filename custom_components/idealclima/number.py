"""IdealClima night setpoint (one per zone)."""
from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import IdealClimaConfigEntry
from .const import COMMAND_CONFIRM_TIMEOUT, MAX_TEMP, MIN_TEMP, TEMP_STEP
from .entity import IdealClimaZoneEntity, async_setup_zone_entities

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IdealClimaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_setup_zone_entities(
        entry,
        async_add_entities,
        lambda coordinator, dev_id: [IdealClimaNightSetpoint(coordinator, dev_id)],
    )


class IdealClimaNightSetpoint(IdealClimaZoneEntity, NumberEntity):
    """Setpoint 'notte' della zona."""

    _attr_translation_key = "setpoint_notte"
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = MIN_TEMP
    _attr_native_max_value = MAX_TEMP
    _attr_native_step = TEMP_STEP
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, dev_id: str) -> None:
        super().__init__(coordinator, dev_id)
        self._attr_unique_id = f"{self._unique_base}_setpoint_night"

    @property
    def native_value(self) -> float | None:
        return self.zone.get("setpoint_night")

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_wait_fresh_setpoints(COMMAND_CONFIRM_TIMEOUT)
        z = self.zone
        day, hum = z.get("setpoint_day"), z.get("setpoint_hum")
        if day is None or hum is None:
            raise HomeAssistantError("Setpoint attuali della zona non disponibili")
        await self.coordinator.async_command(
            self.coordinator.client.set_setpoints(
                int(self.dev_id), float(day), float(value), int(hum)
            )
        )
        self.coordinator.apply_optimistic(self.dev_id, setpoint_night=float(value))
