"""Constants for IdealClima (Integra Link) integration."""
from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "idealclima"
PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
]

# ── Server ──────────────────────────────────────────────────────
SOCKET_URL = "https://link.idealclima.eu"
REST_BASE = "https://link.idealclima.eu"

# ── Socket.IO events ────────────────────────────────────────────
EVT_LOGIN = "login"
EVT_DATA = "data"

# ── REST endpoints ──────────────────────────────────────────────
EP_ACTIVATE = "activate"
EP_COMMAND = "command"

# ── Config keys ─────────────────────────────────────────────────
CONF_USER_ID = "user_id"
CONF_HASH_ID = "hash_id"

# ── Timeouts (s) ────────────────────────────────────────────────
FIRST_DATA_TIMEOUT = 20
COMMAND_CONFIRM_TIMEOUT = 15
REST_TIMEOUT = 15

# ── Clima array indices (confirmed from HAR) ────────────────────
# ["Studio", 1, 1, 27.644, 61, 26.56, 20.59, 1, 0, 1, 27.5, 28, 62, 0, 21, 0, 1,1,1,1,1,1,1]
# In inverno i setpoint cambiano (set separato) e l'umidità vale 0.
# Setpoints payload confirmed from command HAR:
#   values = [setpoint_day, setpoint_night, humidity]
#   → arr[10]=day, arr[11]=night, arr[12]=humidity
C_NAME = 0
C_IS_ON = 1
C_CONNECTED = 2
C_CURRENT_TEMP = 3
C_HUMIDITY = 4          # umidità aria misurata
C_FLOOR_TEMP = 5        # temperatura pavimento / massetto
C_SECONDARY_TEMP = 6    # temperatura secondaria (ritorno?)
C_FLAGS = (7, 8, 9)     # flag attività / valvola — significato da confermare
C_SETPOINT_DAY = 10
C_SETPOINT_NIGHT = 11
C_SETPOINT_HUM = 12
C_MIN_LEN = 13

# ── Main array indices (verificati sulla centralina il 27/09/2026) ─
# es. [1, 0.5, 0.5, 100]
# [0] = stagione: 1 estate, 0 inverno (la v1 lo leggeva come "system_on")
# [1] [2] = isteresi comfort / notte
# [3] = sconosciuto (100)
M_SEASON: int | None = 0
M_HYSTERESIS_COMFORT = 1
M_HYSTERESIS_NIGHT = 2
SEASON_VALUES: dict[object, str] = {1: "summer", 0: "winter"}

# ── REST field names (confirmed from command HAR) ────────────────
F_DEV_ID = "dev_id"
F_DEV_TYPE = "dev_type"
F_ACTION = "action"
F_VALUES = "values"

# ── Action values ────────────────────────────────────────────────
ACT_SETPOINTS = "setpoints"   # confermato
ACT_SEASON = "season"         # confermato: values ["summer"|"winter"]
# (non esiste un comando per spegnere una zona: "turn" viene ignorato)

DT_CLIMA = "clima"
DT_MAIN = "main"

SEA_SUMMER = "summer"
SEA_WINTER = "winter"


# ── Limiti ───────────────────────────────────────────────────────
MIN_HUMIDITY = 30
MAX_HUMIDITY = 80
MIN_TEMP = 5.0
MAX_TEMP = 35.0
TEMP_STEP = 0.5

# ── Services ─────────────────────────────────────────────────────
SERVICE_GET_RAW_STATE = "get_raw_state"
SERVICE_SEND_COMMAND = "send_command"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_DEV_TYPE = "dev_type"
ATTR_DEV_ID = "dev_id"
ATTR_ACTION = "action"
ATTR_VALUES = "values"
