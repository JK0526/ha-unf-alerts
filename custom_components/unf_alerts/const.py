"""Constants for the UnFranchise Alerts integration."""
from zoneinfo import ZoneInfo

DOMAIN = "unf_alerts"
TZ = ZoneInfo("Asia/Taipei")

CONF_TOKEN = "line_token"
CONF_ADMIN_USER = "admin_user_id"
CONF_WEBHOOK_ID = "webhook_id"

OPT_NOTIFY = "notify_service"
OPT_KEEPALIVE = "keep_alive"
OPT_REMOTE_LOGIN = "allow_remote_login"
OPT_LOGIN_TIME = "login_check_time"
OPT_QUERY_TIME = "query_time"
DEFAULT_LOGIN_TIME = "08:30:00"
DEFAULT_QUERY_TIME = "09:00:00"

KEEPALIVE_EVERY_MIN = 15
RETRY_EVERY_MIN = 30
RETRY_UNTIL_HOUR = 21
FAILURE_ALERT_HOUR = 10
HISTORY_LIMIT = 20

LINE_BASE = "https://api.line.me/v2/bot"
SITE_COOKIE_DOMAIN = "tw.unfranchise.com"

PLATFORMS = ["sensor", "binary_sensor", "button"]


def signal(entry_id: str) -> str:
    return f"{DOMAIN}_update_{entry_id}"
