"""IdealClima API client — Socket.IO (push) + REST (commands)."""
from __future__ import annotations

from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
import json
import logging
import re
from typing import Any

import aiohttp
import socketio

from .const import (
    ACT_SEASON,
    ACT_SETPOINTS,
    DT_CLIMA,
    DT_MAIN,
    EP_COMMAND,
    EVT_DATA,
    EVT_LOGIN,
    F_ACTION,
    F_DEV_ID,
    F_DEV_TYPE,
    F_VALUES,
    REST_BASE,
    REST_TIMEOUT,
    SOCKET_URL,
)

_LOGGER = logging.getLogger(__name__)

# Parole intere che, se presenti in una risposta testuale del server, indicano
# un errore (confronto per parola, così "failover" o "errorless" non scattano).
_ERROR_RE = re.compile(
    r"\b(error|errore|missing|invalid|unauthori[sz]ed|denied|not allowed|"
    r"not found|fail|failed|failure)\b",
    re.IGNORECASE,
)
_ERROR_STATUS = {"error", "ko", "nok", "fail", "failed", "false"}

_SECRET_KEYS = {"password", "hash", "username"}
_REDACTED = "**REDACTED**"


def redact(value: Any, secrets: frozenset[str] = frozenset()) -> Any:
    """Remove credentials echoed back by the server (it returns them in 'out').

    Credential keys are always hidden; any other string equal to one of
    `secrets` (user id / hash) is hidden too, so device ids stay readable.
    """
    if isinstance(value, dict):
        return {
            k: (_REDACTED if k in _SECRET_KEYS else redact(v, secrets))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(v, secrets) for v in value]
    if isinstance(value, str) and value in secrets:
        return _REDACTED
    return value


class IdealClimaError(Exception):
    """Base error."""


class IdealClimaConnectionError(IdealClimaError):
    """Server not reachable."""


class IdealClimaCommandError(IdealClimaError):
    """The server refused or did not understand a command."""

    def __init__(self, message: str, response: Any = None) -> None:
        super().__init__(message)
        self.response = response


def _parse_qr(raw: str) -> dict:
    """Parse QR code content (JSON or the app's JS-style notation).

    The app generates:  { id :'00DB602C003A',hash:'ce72e904...'}
    """
    s = raw.strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    s = re.sub(r"([{,])\s*([A-Za-z_][A-Za-z0-9_]*)\s*:", r'\1"\2":', s)
    s = re.sub(r":\s*'([^']*)'", r':"\1"', s)
    return json.loads(s)


def response_error(body: Any) -> str | None:
    """Return an error description if the server response looks like an error.

    The success format of /command is not documented, so this is deliberately
    conservative: it only flags explicit error markers.
    """
    if isinstance(body, dict):
        if body.get("error"):
            return str(body["error"])
        if body.get("err"):
            return str(body["err"])
        status = body.get("status")
        if isinstance(status, str) and status.strip().lower() in _ERROR_STATUS:
            return str(body.get("message") or body.get("msg") or status)
        for key in ("success", "result", "ok"):
            if key in body and body[key] is False:
                return str(body.get("message") or body.get("msg") or f"{key}=false")
        return None
    if isinstance(body, str) and _ERROR_RE.search(body):
        return body.strip()[:200]
    return None


class IdealClimaClient:
    """Client for the IdealClima (Integra Link) cloud gateway.

    Socket.IO login (confirmed from onboarding HAR):
        emit("login", {"id": USER_ID, "username": USER_ID, "password": HASH_ID})

    Setpoints command (confirmed from command HAR):
        POST /command  {id, username, password, dev_id: <int>, dev_type: "clima",
                        action: "setpoints", values: [day, night, humidity]}
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        user_id: str,
        hash_id: str,
        on_data: Callable[[dict], None] | None = None,
        on_connection_change: Callable[[bool], None] | None = None,
    ) -> None:
        self._session = session
        self._user_id = user_id
        self._hash_id = hash_id
        self._on_data = on_data
        self._on_connection_change = on_connection_change
        self._connected = False
        self.last_responses: deque[dict[str, Any]] = deque(maxlen=20)

        # Il certificato del server non è verificabile (scelta della versione
        # originale, mantenuta): il traffico resta cifrato ma non autenticato.
        # ssl_verify=False farebbe creare a engineio un SSLContext dentro l'event
        # loop (chiamata bloccante segnalata da HA): usiamo invece ssl=False di
        # aiohttp, che salta la verifica senza creare contesti.
        self._sio = socketio.AsyncClient(
            http_session=session,
            ssl_verify=True,
            websocket_extra_options={"ssl": False},
            reconnection=True,
            reconnection_attempts=0,
            reconnection_delay=5,
            reconnection_delay_max=60,
            logger=False,
            engineio_logger=False,
        )
        self._sio.on("connect", self._on_connect)
        self._sio.on("connect_error", self._on_connect_error)
        self._sio.on("disconnect", self._on_disconnect)
        self._sio.on(EVT_DATA, self._on_data_evt)

    @property
    def user_id(self) -> str:
        return self._user_id

    # ── connection ───────────────────────────────────────────────

    async def connect(self) -> bool:
        """Open the Socket.IO connection. Returns False on failure."""
        if self._sio.connected:
            return True
        try:
            await self._sio.connect(
                SOCKET_URL, transports=["websocket"], wait_timeout=20
            )
        except socketio.exceptions.ConnectionError as exc:
            if "already connected" in str(exc).lower():
                return True
            _LOGGER.warning("IdealClima: connessione fallita: %s", exc)
            return False
        except Exception as exc:  # noqa: BLE001 — la libreria solleva di tutto
            _LOGGER.warning("IdealClima: connessione fallita: %s", exc)
            return False
        return True

    async def disconnect(self) -> None:
        if self._sio.connected:
            await self._sio.disconnect()
        self._set_connected(False)

    @property
    def connected(self) -> bool:
        return self._connected

    def _set_connected(self, value: bool) -> None:
        if value != self._connected:
            self._connected = value
            if self._on_connection_change:
                self._on_connection_change(value)

    # ── Socket.IO handlers ───────────────────────────────────────

    async def _on_connect(self) -> None:
        _LOGGER.debug("IdealClima: socket connesso, invio login")
        self._set_connected(True)
        await self._sio.emit(EVT_LOGIN, self._auth())

    async def _on_connect_error(self, data: Any = None) -> None:
        _LOGGER.warning("IdealClima: errore di connessione: %s", data)
        self._set_connected(False)

    async def _on_disconnect(self, reason: Any = None) -> None:
        _LOGGER.info("IdealClima: disconnesso: %s", reason)
        self._set_connected(False)

    async def _on_data_evt(self, data: Any) -> None:
        try:
            if isinstance(data, str):
                data = json.loads(data)
        except json.JSONDecodeError as exc:
            _LOGGER.warning("IdealClima: dati non validi dal server: %s", exc)
            return
        if isinstance(data, dict) and self._on_data:
            try:
                self._on_data(data)
            except Exception:
                _LOGGER.exception("IdealClima: errore nell'elaborazione dei dati")

    # ── REST ─────────────────────────────────────────────────────

    def _auth(self) -> dict:
        return {
            "id": self._user_id,
            "username": self._user_id,
            "password": self._hash_id,
        }

    async def _post(self, endpoint: str, payload: dict) -> Any:
        """POST to the REST API and validate the response.

        Raises IdealClimaConnectionError or IdealClimaCommandError.
        """
        public = {k: v for k, v in payload.items() if k not in ("password", "id", "username")}
        try:
            async with self._session.post(
                f"{REST_BASE}/{endpoint}",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=REST_TIMEOUT),
                ssl=False,
            ) as resp:
                status = resp.status
                text = await resp.text()
        except (aiohttp.ClientError, TimeoutError) as exc:
            self._record(endpoint, public, None, f"connessione: {exc}")
            raise IdealClimaConnectionError(
                f"Server IdealClima non raggiungibile: {exc}"
            ) from exc

        try:
            body: Any = json.loads(text)
        except json.JSONDecodeError:
            body = text

        body = redact(body, frozenset({self._user_id, self._hash_id}))
        _LOGGER.debug("IdealClima: POST /%s %s → %s %s", endpoint, public, status, body)

        if status >= 400:
            self._record(endpoint, public, body, f"HTTP {status}")
            raise IdealClimaCommandError(f"HTTP {status}: {body}", body)
        if err := response_error(body):
            self._record(endpoint, public, body, err)
            raise IdealClimaCommandError(err, body)

        self._record(endpoint, public, body, None)
        return body

    def _record(self, endpoint: str, request: dict, response: Any, error: str | None) -> None:
        self.last_responses.append(
            {
                "time": datetime.now(UTC).isoformat(),
                "endpoint": endpoint,
                "request": request,
                "response": response,
                "error": error,
            }
        )

    # ── Public commands ──────────────────────────────────────────

    async def send_command(
        self, dev_type: str, dev_id: int, action: str, values: list
    ) -> Any:
        """Send a generic command to /command."""
        payload = {
            **self._auth(),
            F_DEV_ID: dev_id,
            F_DEV_TYPE: dev_type,
            F_ACTION: action,
            F_VALUES: values,
        }
        return await self._post(EP_COMMAND, payload)

    async def set_setpoints(
        self, device_id: int, setpoint_day: float, setpoint_night: float, humidity: int
    ) -> Any:
        """Set day, night and humidity setpoints (confirmed format)."""
        return await self.send_command(
            DT_CLIMA, device_id, ACT_SETPOINTS, [setpoint_day, setpoint_night, humidity]
        )

    async def set_season(self, season: str) -> Any:
        """Change season ('summer'/'winter'). Payload NOT confirmed."""
        return await self.send_command(DT_MAIN, 0, ACT_SEASON, [season])


    # ── QR helper ────────────────────────────────────────────────

    @staticmethod
    def from_qr(raw: str) -> tuple[str, str] | None:
        """Return (user_id, hash_id) from the QR code content."""
        try:
            d = _parse_qr(raw)
            return str(d["id"]), str(d["hash"])
        except (json.JSONDecodeError, KeyError, ValueError, TypeError) as exc:
            _LOGGER.debug("IdealClima: QR non valido: %s", exc)
            return None
