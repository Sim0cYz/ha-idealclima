"""Config flow for IdealClima."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import IdealClimaClient
from .const import CONF_HASH_ID, CONF_USER_ID, DOMAIN

_LOGGER = logging.getLogger(__name__)

TEST_TIMEOUT = 15


class IdealClimaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for IdealClima."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            result = IdealClimaClient.from_qr(user_input["qr_json"])
            if result is None:
                errors["qr_json"] = "invalid_qr"
            else:
                user_id, hash_id = result
                await self.async_set_unique_id(user_id)
                self._abort_if_unique_id_configured()
                if await _test_connection(self.hass, user_id, hash_id):
                    return self.async_create_entry(
                        title=f"IdealClima {user_id}",
                        data={CONF_USER_ID: user_id, CONF_HASH_ID: hash_id},
                    )
                errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required("qr_json"): str}),
            errors=errors,
        )


async def _test_connection(hass: HomeAssistant, user_id: str, hash_id: str) -> bool:
    """Connect, log in and wait for the first data push."""
    received = asyncio.Event()
    client = IdealClimaClient(
        async_get_clientsession(hass, verify_ssl=False),
        user_id,
        hash_id,
        on_data=lambda _data: received.set(),
    )
    try:
        if not await client.connect():
            return False
        try:
            async with asyncio.timeout(TEST_TIMEOUT):
                await received.wait()
        except TimeoutError:
            _LOGGER.warning("IdealClima: nessun dato durante il test (credenziali errate?)")
            return False
        return True
    finally:
        await client.disconnect()
