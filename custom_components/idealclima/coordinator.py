"""Push coordinator for IdealClima: keeps the socket alive and the parsed state."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
import logging
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval

from .api import IdealClimaClient, IdealClimaCommandError, IdealClimaConnectionError
from .const import (
    C_CONNECTED,
    C_CURRENT_TEMP,
    C_FLAGS,
    C_FLOOR_TEMP,
    C_HUMIDITY,
    C_IS_ON,
    C_MIN_LEN,
    C_NAME,
    C_SECONDARY_TEMP,
    C_SETPOINT_DAY,
    C_SETPOINT_HUM,
    C_SETPOINT_NIGHT,
    CONF_HASH_ID,
    CONF_USER_ID,
    DOMAIN,
    M_HYSTERESIS_COMFORT,
    M_HYSTERESIS_NIGHT,
    M_SEASON,
    SEASON_VALUES,
)

_LOGGER = logging.getLogger(__name__)

WATCHDOG_INTERVAL = timedelta(seconds=60)


class IdealClimaCoordinator:
    """Owns the client and the latest state pushed by the server.

    state = {
      "clima": {"1": {"name": "Studio", "is_on": True, "connected": True,
                      "current_temp": 27.6, "humidity": 61, "floor_temp": 26.5,
                      "secondary_temp": 20.6, "setpoint_day": 27.5,
                      "setpoint_night": 28.0, "setpoint_hum": 62,
                      "flags": [1, 0, 1]}, ...},
      "main": {"hysteresis_comfort": .., "hysteresis_night": ..},
      "season": "summer" | "winter" | None,   # None = sconosciuta
    }
    """

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, session: aiohttp.ClientSession
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.signal = f"{DOMAIN}_{entry.entry_id}_update"
        # Inviato con il dev_id quando compare una zona non vista all'avvio.
        self.new_zone_signal = f"{DOMAIN}_{entry.entry_id}_new_zone"
        self.state: dict[str, Any] = {"clima": {}, "main": {}, "season": None}
        self.raw: dict[str, Any] = {}
        self.last_data: datetime | None = None
        self._first_data = asyncio.Event()
        self._unsub_watchdog: Callable[[], None] | None = None

        # Dopo un cambio stagione la centralina ricarica i setpoint per zona:
        # chi ricompone un comando setpoints deve attendere il push successivo
        # per non riscrivere i valori della stagione precedente.
        self.awaiting_season_setpoints = False
        self._clima_seq = 0
        self._season_pending_seq = 0

        self.client = IdealClimaClient(
            session,
            entry.data[CONF_USER_ID],
            entry.data[CONF_HASH_ID],
            on_data=self._on_data,
            on_connection_change=self._on_connection_change,
        )

    # ── lifecycle ────────────────────────────────────────────────

    async def async_start(self) -> None:
        await self.client.connect()
        self._unsub_watchdog = async_track_time_interval(
            self.hass, self._async_watchdog, WATCHDOG_INTERVAL
        )

    async def async_stop(self) -> None:
        if self._unsub_watchdog:
            self._unsub_watchdog()
            self._unsub_watchdog = None
        await self.client.disconnect()

    async def async_wait_first_data(self, timeout: float) -> bool:
        try:
            async with asyncio.timeout(timeout):
                await self._first_data.wait()
        except TimeoutError:
            return False
        return True

    async def _async_watchdog(self, _now: datetime | None = None) -> None:
        if not self.client.connected:
            _LOGGER.debug("IdealClima: watchdog — riconnessione")
            await self.client.connect()

    @property
    def connected(self) -> bool:
        return self.client.connected

    @property
    def season_known(self) -> bool:
        """True once the gateway has actually reported the current season."""
        return self.state["season"] is not None

    # ── incoming data ────────────────────────────────────────────

    @callback
    def _on_connection_change(self, connected: bool) -> None:
        # Fa ricalcolare "available" alle entità (siamo già nell'event loop).
        async_dispatcher_send(self.hass, self.signal)

    @callback
    def _on_data(self, data: dict) -> None:
        for key, value in data.items():
            self.raw[key] = value
        changed = False
        known_zones = set(self.state["clima"])
        if "clima" in data:
            changed |= self._parse_clima(data["clima"])
            self._clima_seq += 1
            if (
                self.awaiting_season_setpoints
                and self._clima_seq > self._season_pending_seq
            ):
                # È arrivato un push "clima" successivo al cambio stagione:
                # i setpoint della nuova stagione sono ora nello stato.
                self.awaiting_season_setpoints = False
        if "main" in data:
            changed |= self._parse_main(data["main"])
        self.last_data = datetime.now(UTC)
        if self.state["clima"]:
            self._first_data.set()
        if changed:
            async_dispatcher_send(self.hass, self.signal)
        # Zone comparse dopo il setup: le piattaforme creano le nuove entità.
        # (Prima del primo dato le piattaforme non sono ancora caricate e
        # leggeranno comunque tutte le zone presenti in state.)
        for dev_id in self.state["clima"].keys() - known_zones:
            _LOGGER.info("IdealClima: nuova zona %s", dev_id)
            async_dispatcher_send(self.hass, self.new_zone_signal, dev_id)

    def _parse_clima(self, devices: Any) -> bool:
        if not isinstance(devices, list):
            return False
        changed = False
        for item in devices:
            if not isinstance(item, dict) or "end" in item:
                continue
            for dev_id, arr in item.items():
                if not isinstance(arr, list) or len(arr) < C_MIN_LEN:
                    _LOGGER.debug("IdealClima: zona %s ignorata: %s", dev_id, arr)
                    continue
                parsed = {
                    "name": arr[C_NAME],
                    "is_on": bool(arr[C_IS_ON]),
                    "connected": bool(arr[C_CONNECTED]),
                    "current_temp": _num(arr[C_CURRENT_TEMP]),
                    "humidity": _num(arr[C_HUMIDITY]),
                    "floor_temp": _num(arr[C_FLOOR_TEMP]),
                    "secondary_temp": _num(arr[C_SECONDARY_TEMP]),
                    "setpoint_day": _num(arr[C_SETPOINT_DAY]),
                    "setpoint_night": _num(arr[C_SETPOINT_NIGHT]),
                    "setpoint_hum": _num(arr[C_SETPOINT_HUM]),  # 0 in inverno
                    "flags": [arr[i] for i in C_FLAGS],
                }
                key = str(dev_id)
                if self.state["clima"].get(key) != parsed:
                    self.state["clima"][key] = parsed
                    changed = True
        return changed

    def _parse_main(self, arr: Any) -> bool:
        if not isinstance(arr, list) or len(arr) <= M_HYSTERESIS_NIGHT:
            return False
        parsed = {
            "hysteresis_comfort": arr[M_HYSTERESIS_COMFORT],
            "hysteresis_night": arr[M_HYSTERESIS_NIGHT],
        }
        season = self.state["season"]
        if M_SEASON is not None and len(arr) > M_SEASON:
            season = SEASON_VALUES.get(arr[M_SEASON])
        changed = parsed != self.state["main"] or season != self.state["season"]
        self.state["main"] = parsed
        self.state["season"] = season
        return changed

    # ── helpers for entities ─────────────────────────────────────

    def zone(self, dev_id: str) -> dict[str, Any]:
        return self.state["clima"].get(dev_id, {})

    @callback
    def apply_optimistic(self, dev_id: str, **fields: Any) -> None:
        """Update local state right after a confirmed command."""
        if dev_id in self.state["clima"]:
            self.state["clima"][dev_id].update(fields)
            async_dispatcher_send(self.hass, self.signal)

    @callback
    def note_season_command(self) -> None:
        """Segna che è stato inviato un cambio stagione.

        I setpoint per zona cambieranno al prossimo push "clima": finché non
        arriva, async_wait_fresh_setpoints fa attendere chi deve ricomporre un
        comando setpoints.
        """
        self.awaiting_season_setpoints = True
        self._season_pending_seq = self._clima_seq

    async def async_wait_fresh_setpoints(self, timeout: float) -> bool:
        """Attende i setpoint aggiornati dopo un cambio stagione.

        Ritorna subito True se non c'è un cambio stagione in sospeso; altrimenti
        attende (fino a timeout) il push "clima" successivo al comando.
        """
        if not self.awaiting_season_setpoints:
            return True
        return await self.async_wait_for(
            lambda: not self.awaiting_season_setpoints, timeout
        )

    async def async_wait_for(self, predicate: Callable[[], bool], timeout: float) -> bool:
        """Wait until the pushed state satisfies predicate."""
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while loop.time() < end:
            if predicate():
                return True
            await asyncio.sleep(0.5)
        return predicate()

    async def async_command(self, coro: Any) -> Any:
        """Run a client command translating errors for Home Assistant."""
        try:
            return await coro
        except IdealClimaConnectionError as exc:
            raise HomeAssistantError(str(exc)) from exc
        except IdealClimaCommandError as exc:
            raise HomeAssistantError(
                f"La centralina IdealClima ha rifiutato il comando: {exc}"
            ) from exc


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return value
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
