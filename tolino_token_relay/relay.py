"""tolino token relay: forwards exactly one kind of request to thalia.de.

This add-on runs at home and forwards the tolino token requests of the server
running the TRMNL service over the home connection.

It is not a general proxy: the only target is TOKEN_URL, only POST, only with
the shared secret in the X-Relay-Secret header, bodies capped at 4 KB. It logs
status codes, never tokens or bodies. Standard library only.
"""

import hmac
import json
import os
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN_URL = "https://thalia.de/auth/oauth2/token"
PORT = 8787
MAX_BODY = 4096
TIMEOUT = 30
# Add-on options from the HA UI; RELAY_OPTIONS overrides the path for local tests
OPTIONS_FILE = os.getenv("RELAY_OPTIONS", "/data/options.json")


def load_secret() -> str:
    with open(OPTIONS_FILE, encoding="utf-8") as f:
        secret = json.load(f).get("secret", "")
    if len(secret) < 24:
        sys.exit("Option 'secret' must be set (at least 24 characters) — see the add-on docs.")
    return secret


SECRET = load_secret().encode()


class Handler(BaseHTTPRequestHandler):
    server_version = "tolino-token-relay/1.0"
    sys_version = ""

    def _reply(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._reply(200, b'{"ok": true}')
        else:
            self._reply(404, b'{"error": "not found"}')

    def do_POST(self):
        path, _, query = self.path.partition("?")
        if path != "/thalia/token":
            return self._reply(404, b'{"error": "not found"}')
        given = self.headers.get("X-Relay-Secret", "").encode()
        if not hmac.compare_digest(given, SECRET):
            # 407, not 401/403: the client must not mistake this for thalia's answer
            return self._reply(407, b'{"error": "relay secret rejected"}')
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._reply(413, b'{"error": "body too large"}')
        body = self.rfile.read(length)

        req = urllib.request.Request(
            TOKEN_URL + (f"?{query}" if query else ""), data=body, method="POST",
            headers={
                "Content-Type": self.headers.get("Content-Type", "application/x-www-form-urlencoded"),
                "User-Agent": self.headers.get("User-Agent", "tolino-token-relay"),
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                status, data, ctype = resp.status, resp.read(), resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as err:   # thalia answered with an error status: pass it on
            status, data, ctype = err.code, err.read(), err.headers.get("Content-Type", "")
        except (urllib.error.URLError, TimeoutError) as err:
            self.log_message("upstream unreachable: %s", err)
            return self._reply(502, b'{"error": "thalia.de unreachable from relay"}')
        self._reply(status, data, ctype or "application/octet-stream")

    def log_message(self, fmt, *args):
        # Default logging prints the request line incl. query (client_secret) — keep it terse.
        sys.stdout.write("%s %s\n" % (self.address_string(), fmt % args if args else fmt))

    def log_request(self, code="-", size="-"):
        path = self.path.partition("?")[0]
        sys.stdout.write(f"{self.address_string()} {self.command} {path} -> {code}\n")


if __name__ == "__main__":
    print(f"tolino token relay listening on :{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
