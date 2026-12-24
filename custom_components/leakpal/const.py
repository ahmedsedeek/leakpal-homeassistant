"""Constants for the LeakPal integration."""

DOMAIN = "leakpal"

CONF_WEBHOOK_URL = "webhook_url"
CONF_SENSORS = "sensors"
CONF_WET_SECONDS = "wet_seconds"

DEFAULT_WET_SECONDS = 0
MAX_WET_SECONDS = 600

# Only LeakPal's own host is accepted, so the token is never sent elsewhere.
HOOK_PREFIX = "https://mcp.leakpal.com/hook/"
TOKEN_RE = r"^[0-9a-f]{32}$"

HAZARDS = ("water", "freeze", "gas_co_smoke")
SOURCE_MAX = 80

SERVICE_SEND_ALERT = "send_alert"
