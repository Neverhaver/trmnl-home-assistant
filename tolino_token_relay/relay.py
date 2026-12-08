"""tolino token relay: forwards exactly one kind of request to thalia.de.

This add-on runs at home and forwards the tolino token requests of the server
running the TRMNL service over the home connection.

It is not a general proxy: the only target is TOKEN_URL, only POST, only with
the shared secret in the X-Relay-Secret header, bodies capped at 4 KB. It logs
status codes, never tokens or bodies. Standard library only.

Requests are also limited by source address (option allowed_clients). The
Tailscale add-on hands tailnet connections to the published port via the host,
so they arrive from HA's Docker gateway 172.30.32.1, while home-network devices
keep their own address. The default therefore admits Tailscale and refuses the
home network.
"""

import hmac
import ipaddress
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


DEFAULT_ALLOWED_CLIENTS = ["172.30.32.1"]

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def load_options() -> tuple[str, list[Network]]:
    with open(OPTIONS_FILE, encoding="utf-8") as f:
        options = json.load(f)
    secret = options.get("secret", "")
    if len(secret) < 24:
        sys.exit("Option 'secret' must be set (at least 24 characters) — see the add-on docs.")
    try:
        allowed = [ipaddress.ip_network(entry.strip(), strict=False)
                   for entry in options.get("allowed_clients", DEFAULT_ALLOWED_CLIENTS)
                   if entry.strip()]
    except ValueError as err:
        sys.exit(f"Option 'allowed_clients' has an invalid entry: {err}")
    return secret, allowed


_secret, ALLOWED_CLIENTS = load_options()
SECRET = _secret.encode()


def client_allowed(address: str) -> bool:
    """True if the source address is admitted; an empty allowed_clients admits all."""
    if not ALLOWED_CLIENTS:
        return True
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in net for net in ALLOWED_CLIENTS)


class Handler(BaseHTTPRequestHandler):
    server_version = "tolino-token-relay/1.1"
    sys_version = ""

    def _reply(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _refuse_source(self) -> bool:
        """Answer 407 and return True if the client address is not admitted."""
        if client_allowed(self.client_address[0]):
            return False
        # 407 like a wrong secret, not 403: thalia's own block answers 403
        self._reply(407, b'{"error": "relay refuses this client address"}')
        return True

    def do_GET(self):
        if self._refuse_source():
            return
        if self.path == "/health":
            self._reply(200, b'{"ok": true}')
        else:
            self._reply(404, b'{"error": "not found"}')

    def do_POST(self):
        if self._refuse_source():
            return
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
    admitted = ", ".join(map(str, ALLOWED_CLIENTS)) or "all addresses"
    print(f"tolino token relay listening on :{PORT}, admitting {admitted}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
