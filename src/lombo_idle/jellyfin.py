"""A small Jellyfin client, standard library only: read the accounts, and set one account's policy.

Authentication uses an API key (Jellyfin: Dashboard > API Keys) in the Authorization header.
Every failure becomes a JellyfinError with a short message, so callers print it instead of crashing.
"""

import json
import urllib.error
import urllib.request
from typing import Any, cast
from urllib.parse import quote


class JellyfinError(Exception):
    """A request failed. The message names the path and the reason."""


class Jellyfin:
    def __init__(self, base_url: str, api_key: str, timeout: float = 10):
        self.base = base_url.rstrip("/")
        self.key = api_key
        self.timeout = timeout

    def _call(self, path: str, auth: bool = True, body: Any = None) -> Any:
        """GET, or POST when a body is given. An empty answer (204) returns None."""
        data = None if body is None else json.dumps(body).encode()
        # S310 is silenced here and below: config.py only accepts http(s) URLs.
        req = urllib.request.Request(self.base + path, data=data, method="GET" if data is None else "POST")  # noqa: S310
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if auth:
            req.add_header("Authorization", f'MediaBrowser Token="{self.key}"')
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310
                raw = resp.read()
                return json.loads(raw) if raw.strip() else None
        except urllib.error.HTTPError as e:
            raise JellyfinError(f"{path}: HTTP {e.code}") from e
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise JellyfinError(f"{path}: {e}") from e

    def public_info(self) -> dict[str, Any]:
        """Server name and version. Needs no key, so it tells 'unreachable' apart from 'bad key'."""
        return cast(dict[str, Any], self._call("/System/Info/Public", auth=False))

    def info(self) -> dict[str, Any]:
        """Needs a valid key."""
        return cast(dict[str, Any], self._call("/System/Info"))

    def users(self) -> list[dict[str, Any]]:
        """Every account, with Policy, LastActivityDate and LastLoginDate."""
        rows = self._call("/Users")
        if not isinstance(rows, list):
            raise JellyfinError("/Users: not a list")
        return cast(list[dict[str, Any]], rows)

    def user(self, user_id: str) -> dict[str, Any]:
        return cast(dict[str, Any], self._call(f"/Users/{quote(user_id)}"))

    def set_policy(self, user_id: str, policy: dict[str, Any]) -> None:
        """Replaces the whole policy, so pass the one just read with only your field changed."""
        self._call(f"/Users/{quote(user_id)}/Policy", body=policy)
