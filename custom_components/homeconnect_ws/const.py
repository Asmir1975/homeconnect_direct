"""Constants."""

from __future__ import annotations

from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "homeconnect_ws"
PLATFORMS: Final = [
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.SELECT,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.LIGHT,
    Platform.FAN,
]

CONF_PSK: Final = "psk"
CONF_AES_IV: Final = "aes_iv"
CONF_FILE: Final = "file"
CONF_MANUAL_HOST: Final = "manual_host"
CONF_DEV_SETUP_FROM_DUMP: Final = "setup_from_dump_enabled"
CONF_DEV_OVERRIDE_HOST: Final = "override_host"
CONF_DEV_OVERRIDE_PSK: Final = "override_psk"

MAX_RECONECT_TIME: Final = 300

# Backoff for the initial connect loop in the coordinator (seconds). Separate from
# the library's own reconnect backoff, which only covers an already-established session.
INITIAL_CONNECT_BACKOFF: Final = 2
MAX_CONNECT_BACKOFF: Final = 60
CONNECT_FAILURES_BEFORE_NOTICE: Final = 4

CONF_FILTER_UNSAVED_FAVORITES: Final = "filter_unsaved_favorites"
# Own folder in config/, so the config folder itself stays tidy.
EXPORT_DIR: Final = "homeconnect_direct_export"
# One debug log covers all appliances, diagnostics are one file per appliance.
DEBUG_LOG_DIR: Final = "debug_logs"
DIAGNOSTICS_DIR: Final = "diagnostics"
DEBUG_LOG_PREFIX: Final = f"{DOMAIN}_debug_"

# Cavity positions with a translated name, as listed by CavitySelector
OVEN_CAVITY_POSITIONS = ("Bottom", "Top")

# Events every appliance reports the same way about its software.
SOFTWARE_EVENT_PREFIX = "BSH.Common.Event.Software"
