"""A fake Jellyfin and a fake webhook on localhost, so tests need no real server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest


def account(uid, name=None, admin=False, disabled=False, active="2026-09-01T10:00:00.1234567Z", login=None):
    return {
        "Id": uid,
        "Name": name or uid,
        "Policy": {
            "IsAdministrator": admin,
            "IsDisabled": disabled,
            "EnableAllFolders": True,
            "AuthenticationProviderId": "Default",
        },
        "LastActivityDate": active,
        "LastLoginDate": login,
    }


class Fake:
    def __init__(self):
        self.requests: list[dict] = []
        self.key = "good-key"
        self.users = [account("u-admin", "Admin", admin=True, active="2020-01-01T00:00:00Z")]
        self.fail_policy = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, code, payload=None):
                data = b"" if code == 204 else json.dumps(payload if payload is not None else {}).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _user(self, uid):
                return next((u for u in outer.users if u["Id"] == uid), None)

            def do_GET(self):
                outer.requests.append({"method": "GET", "path": self.path, "auth": self.headers.get("Authorization")})
                if self.path == "/System/Info/Public":
                    return self._reply(200, {"ServerName": "Fake", "Version": "0.0.0"})
                if self.headers.get("Authorization") != f'MediaBrowser Token="{outer.key}"':
                    return self._reply(401)
                if self.path == "/System/Info":
                    return self._reply(200, {"ServerName": "Fake"})
                if self.path == "/Users":
                    return self._reply(200, outer.users)
                if self.path.startswith("/Users/") and (u := self._user(self.path.split("/")[2])):
                    return self._reply(200, u)
                return self._reply(404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"null")
                outer.requests.append({"method": "POST", "path": self.path, "body": body})
                if self.path.startswith("/Users/") and self.path.endswith("/Policy"):
                    if outer.fail_policy:
                        return self._reply(500)
                    u = self._user(self.path.split("/")[2])
                    if u is None:
                        return self._reply(404)
                    u["Policy"] = body
                return self._reply(204)

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def posts(self, prefix="/"):
        return [r for r in self.requests if r["method"] == "POST" and r["path"].startswith(prefix)]

    def hooks(self):
        return [r["body"]["content"] for r in self.posts("/hook")]


@pytest.fixture
def fake():
    f = Fake()
    yield f
    f.server.shutdown()


@pytest.fixture
def env(fake, tmp_path):
    return {
        "LOMBO_IDLE_JELLYFIN_URL": fake.url,
        "LOMBO_IDLE_JELLYFIN_API_KEY": "good-key",
        "LOMBO_IDLE_WEBHOOK_URL": fake.url + "/hook",
        "LOMBO_IDLE_STATE_FILE": str(tmp_path / "data" / "state.json"),
    }
