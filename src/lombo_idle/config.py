"""Settings, read once from environment variables (see .env.example).

Every setting has a LOMBO_IDLE_ prefix so it never collides with another container's variables.
A bad value stops the app at start-up with a message that names the variable.
"""

from dataclasses import dataclass, field
from urllib.parse import urlparse

from .core import Rules

PREFIX = "LOMBO_IDLE_"

# Every setting, so a test can keep .env.example in sync.
SETTINGS = (
    "JELLYFIN_URL",
    "JELLYFIN_API_KEY",
    "WEBHOOK_URL",
    "DRY_RUN",
    "MODE",
    "INACTIVE_DAYS",
    "WARN_DAYS",
    "MAX_DISABLE_PER_RUN",
    "IGNORE_USERS",
    "STATE_FILE",
    "INTERVAL_SECONDS",
)


class ConfigError(Exception):
    """A setting is missing or invalid. The message says which one and what to do."""


@dataclass(frozen=True)
class Config:
    jellyfin_url: str
    jellyfin_api_key: str
    webhook_url: str | None
    dry_run: bool
    interval_seconds: int
    rules: Rules
    ignore: frozenset[str] = field(default_factory=frozenset)
    state_file: str = "/data/state.json"


def _truthy(value: str, name: str) -> bool:
    """Strict on/off: a typo such as DRY_RUN=treu is an error, never a silent 'off'."""
    word = value.strip().lower()
    if word in {"1", "true", "yes", "on"}:
        return True
    if word in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{PREFIX}{name} must be true or false (got {value!r})")


def from_env(env: dict[str, str]) -> Config:
    def get(name: str, default: str = "") -> str:
        return (env.get(PREFIX + name) or default).strip()

    def whole(name: str, default: int, low: int, what: str) -> int:
        try:
            n = int(get(name, str(default)))
        except ValueError:
            raise ConfigError(f"{PREFIX}{name} must be a whole number of {what}") from None
        if n < low:
            raise ConfigError(f"{PREFIX}{name} must be at least {low}")
        return n

    url = get("JELLYFIN_URL").rstrip("/")
    if urlparse(url).scheme not in {"http", "https"} or not urlparse(url).netloc:
        raise ConfigError(f"{PREFIX}JELLYFIN_URL must be a full URL such as http://jellyfin:8096 (got {url!r})")

    key = get("JELLYFIN_API_KEY")
    if not key or key == "changeme":
        raise ConfigError(f"{PREFIX}JELLYFIN_API_KEY is not set. Create one in Jellyfin: Dashboard > API Keys.")

    webhook = get("WEBHOOK_URL") or None
    if webhook and urlparse(webhook).scheme not in {"http", "https"}:
        raise ConfigError(f"{PREFIX}WEBHOOK_URL must start with http:// or https:// (or be empty)")

    mode = get("MODE", "report").lower()
    if mode not in {"report", "disable"}:
        raise ConfigError(f"{PREFIX}MODE must be report or disable (got {mode!r})")

    days = whole("INACTIVE_DAYS", 60, 7, "days")
    warn = whole("WARN_DAYS", 0, 0, "days")
    if warn >= days:
        raise ConfigError(f"{PREFIX}WARN_DAYS must be less than {PREFIX}INACTIVE_DAYS ({days})")
    cap = whole("MAX_DISABLE_PER_RUN", 3, 1, "accounts")
    interval = whole("INTERVAL_SECONDS", 86400, 60, "seconds")
    ignore = frozenset(n.strip().lower() for n in get("IGNORE_USERS").split(",") if n.strip())
    state_file = get("STATE_FILE", "/data/state.json")

    # Safe by default: nothing changes anything until the person sets DRY_RUN=false.
    dry = _truthy(get("DRY_RUN", "true") or "true", "DRY_RUN")
    return Config(url, key, webhook, dry, interval, Rules(mode, days, warn, cap), ignore, state_file)
