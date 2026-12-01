"""Base entities for IdealClima."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import IdealClimaCoordinator

if TYPE_CHECKING:
    from . import IdealClimaConfigEntry


@callback
def async_setup_zone_entities(
    entry: IdealClimaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    factory: Callable[[IdealClimaCoordinator, str], Iterable[Entity]],
) -> None:
    """Add entities for current zones and for zones that appear later."""
    coordinator = entry.runtime_data
    async_add_entities(
        entity for dev_id in coordinator.state["clima"] for entity in factory(coordinator, dev_id)
    )

    @callback
    def _async_new_zone(dev_id: str) -> None:
        async_add_entities(factory(coordinator, dev_id))

    entry.async_on_unload(
        async_dispatcher_connect(
            coordinator.hass, coordinator.new_zone_signal, _async_new_zone
        )
    )


def hub_identifier(coordinator: IdealClimaCoordinator) -> tuple[str, str]:
    return (DOMAIN, coordinator.client.user_id)


def zone_unique_base(coordinator: IdealClimaCoordinator, dev_id: str) -> str:
    """Same base unique_id as v1 — keeps entity ids, history and automations."""
    return f"{DOMAIN}_{coordinator.client.user_id}_{dev_id}"


class IdealClimaBaseEntity(Entity):
    """Push-updated entity bound to the coordinator."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, coordinator: IdealClimaCoordinator) -> None:
        self.coordinator = coordinator

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self.coordinator.signal, self._handle_update
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self.coordinator.connected


class IdealClimaHubEntity(IdealClimaBaseEntity):
    """Entity attached to the gateway (system-wide settings)."""

    def __init__(self, coordinator: IdealClimaCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={hub_identifier(coordinator)},
            name="IdealClima",
            manufacturer="IdealClima",
            model="Integra Link",
            serial_number=coordinator.client.user_id,
        )


class IdealClimaZoneEntity(IdealClimaBaseEntity):
    """Entity attached to one thermostat zone."""

    def __init__(self, coordinator: IdealClimaCoordinator, dev_id: str) -> None:
        super().__init__(coordinator)
        self.dev_id = dev_id
        self._unique_base = zone_unique_base(coordinator, dev_id)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._unique_base)},
            name=self.zone.get("name") or f"Zona {dev_id}",
            manufacturer="IdealClima",
            model="Integra Link Thermostat",
            via_device=hub_identifier(coordinator),
        )

    @property
    def zone(self) -> dict[str, Any]:
        return self.coordinator.zone(self.dev_id)

    @property
    def available(self) -> bool:
        return self.coordinator.connected and bool(self.zone.get("connected"))
