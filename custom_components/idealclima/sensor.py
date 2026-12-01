"""IdealClima sensors: floor temperature, dew point (from the gateway), humidity.

L'indice 6 dell'array zona ("secondary_temp" nella v1) è il punto di rugiada
calcolato dalla centralina: è circa 1 °C sopra la formula di Magnus, probabilmente
per un margine di sicurezza anticondensa.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import IdealClimaConfigEntry
from .entity import IdealClimaZoneEntity, async_setup_zone_entities

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class IdealClimaSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], float | None]


SENSORS: tuple[IdealClimaSensorDescription, ...] = (
    # stessi suffissi unique_id della v1 → stesse entità e stesso storico
    IdealClimaSensorDescription(
        key="floor_temp",
        translation_key="temperatura_massetto",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        value_fn=lambda z: z.get("floor_temp"),
    ),
    IdealClimaSensorDescription(
        key="secondary_temp",
        translation_key="punto_di_rugiada",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        value_fn=lambda z: z.get("secondary_temp"),
    ),
    # nuovi
    IdealClimaSensorDescription(
        key="humidity",
        translation_key="umidita",
        device_class=SensorDeviceClass.HUMIDITY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value_fn=lambda z: z.get("humidity"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IdealClimaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_setup_zone_entities(
        entry,
        async_add_entities,
        lambda coordinator, dev_id: [
            IdealClimaSensor(coordinator, dev_id, description) for description in SENSORS
        ],
    )


class IdealClimaSensor(IdealClimaZoneEntity, SensorEntity):
    entity_description: IdealClimaSensorDescription

    def __init__(self, coordinator, dev_id: str, description: IdealClimaSensorDescription) -> None:
        super().__init__(coordinator, dev_id)
        self.entity_description = description
        self._attr_unique_id = f"{self._unique_base}_{description.key}"

    @property
    def native_value(self) -> float | None:
        return self.entity_description.value_fn(self.zone)
