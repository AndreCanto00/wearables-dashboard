"""Read-only WHOOP v2 client: local OAuth consent and paginated collection reads.

No OAuth tokens or API payloads are written to disk or printed.
"""

import argparse
import getpass
import http.client
import json
import os
import secrets
import socket
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PRIVATE_DIR = Path.home() / ".config/wearables-dashboard"
CONFIG_PATH = PRIVATE_DIR / "whoop-oauth.json"
CALLBACK_PORT = 8766
REDIRECT_URI = f"https://localhost:{CALLBACK_PORT}/whoop/callback"
BASE_URL = "https://api.prod.whoop.com"
SCOPES = "read:cycles read:recovery read:sleep read:workout"
USER_AGENT = "TrainingRecoveryLocalProbe/0.1"
COLLECTIONS = {
    "cycles": "/developer/v2/cycle",
    "recovery": "/developer/v2/recovery",
    "sleeps": "/developer/v2/activity/sleep",
    "workouts": "/developer/v2/activity/workout",
}
OAUTH_ERROR_CODES = {
    "invalid_client", "invalid_grant", "invalid_request", "invalid_scope",
    "unauthorized_client", "unsupported_grant_type",
}


class WhoopError(ValueError):
    """A WHOOP failure with a category that is safe to log and display."""

    def __init__(self, message, category):
        super().__init__(message)
        self.category = category


def http_category(status):
    if status in (401, 403):
        return "authorization"
    if status == 429:
        return "rate_limit"
    if status == 408 or status >= 500:
        return "unavailable"
    return "request"


def oauth_error(error):
    """Describe a failed token request without its response details."""
    media_type = error.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    is_json = media_type == "application/json" or media_type.endswith("+json")
    content_type = media_type if is_json or media_type in {"text/html", "text/plain"} else "other"
    code = None
    if is_json:
        try:
            parsed = json.loads(error.read(2048))
            if isinstance(parsed, dict) and parsed.get("error") in OAUTH_ERROR_CODES:
                code = parsed["error"]
        except (ValueError, UnicodeDecodeError):
            pass
    detail = f", OAuth error {code}" if code else ""
    if code == "invalid_grant":
        category = "authorization"
    elif code in ("invalid_client", "unauthorized_client"):
        category = "app_credentials"
    else:
        category = http_category(error.code)
    return WhoopError(
        f"WHOOP HTTP {error.code} during OAuth token exchange (response {content_type}{detail})", category)


def setup():
    PRIVATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    if CONFIG_PATH.exists():
        raise ValueError(f"File already exists: {CONFIG_PATH}. It was not overwritten.")
    client_id = getpass.getpass("WHOOP Client ID (hidden input): ").strip()
    client_secret = getpass.getpass("WHOOP Client Secret (hidden input): ").strip()
    if not client_id or not client_secret:
        raise ValueError("Client ID and Secret are required")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(CONFIG_PATH, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        json.dump({"client_id": client_id, "client_secret": client_secret}, file)
    print(f"Credentials saved only in {CONFIG_PATH} (0600 permissions).")


def credentials():
    stat = CONFIG_PATH.stat()
    if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
        raise ValueError(f"The file {CONFIG_PATH} must be owned by the user and have 0600 permissions")
    with CONFIG_PATH.open(encoding="utf-8") as file:
        value = json.load(file)
    if not value.get("client_id") or not value.get("client_secret"):
        raise ValueError("Client ID or Secret is missing from the private file")
    return value


def oauth_code(client_id, cert, key, *, scopes=SCOPES):
    state = secrets.token_urlsafe(24)
    result = {}
    done = threading.Event()

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass  # The query string contains the one-time authorization code.

        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path != "/whoop/callback":
                self.send_error(404)
                return
            query = urllib.parse.parse_qs(parsed.query)
            if query.get("state", [None])[0] != state:
                result["error"] = "Invalid OAuth state"
            elif "error" in query:
                result["error"] = "WHOOP authorization was denied"
            elif "code" in query:
                result["code"] = query["code"][0]
            else:
                result["error"] = "OAuth code is missing"
            body = b"<html><script>history.replaceState(null,'','/whoop/callback')</script><body>Authorization received. Return to the terminal to check the result.</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            done.set()

    class IPv6Server(ThreadingHTTPServer):
        address_family = socket.AF_INET6

        def server_bind(self):
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            super().server_bind()

    servers = []
    threads = []
    try:
        servers.append(ThreadingHTTPServer(("127.0.0.1", CALLBACK_PORT), Callback))
        servers.append(IPv6Server(("::1", CALLBACK_PORT), Callback))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        for server in servers:
            server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            threads.append(thread)
        params = urllib.parse.urlencode({
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": REDIRECT_URI,
            "scope": scopes,
            "state": state,
        })
        print("Opening WHOOP consent in the browser. Approve only read-only scopes.", flush=True)
        print(f"The localhost HTTPS certificate is temporary: the browser may ask you to confirm it at {REDIRECT_URI}.", flush=True)
        if not webbrowser.open(f"{BASE_URL}/oauth/oauth2/auth?{params}"):
            raise RuntimeError("WHOOP browser window did not open")
        if not done.wait(300):
            raise TimeoutError("No redirect was received within 5 minutes")
        if "error" in result:
            raise ValueError(result["error"])
        return result["code"]
    finally:
        for server, thread in zip(servers, threads, strict=False):
            server.shutdown()
            thread.join(timeout=3)
        for server in servers:
            server.server_close()


def collection(token, name, path, start, end, *, max_pages=10):
    records = []
    next_token = None
    seen_tokens = set()
    for _ in range(max_pages):
        params = {"start": start, "end": end, "limit": 25}
        if next_token:
            params["nextToken"] = next_token
        request = urllib.request.Request(
            f"{BASE_URL}{path}?{urllib.parse.urlencode(params)}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                page = json.load(response)
        except urllib.error.HTTPError as error:
            raise WhoopError(f"WHOOP HTTP {error.code} while reading {name}", http_category(error.code)) from None
        except (OSError, http.client.HTTPException):
            raise WhoopError(f"WHOOP connection failed while reading {name}", "unavailable") from None
        except ValueError:
            raise WhoopError(f"WHOOP returned invalid JSON for {name}", "invalid_response") from None
        if not isinstance(page, dict):
            raise WhoopError(f"WHOOP returned an unexpected page for {name}", "invalid_response")
        records.extend(page.get("records", []))
        next_token = page.get("next_token")
        if not next_token:
            return records
        if next_token in seen_tokens:
            raise WhoopError(f"{name} pagination: repeated cursor", "invalid_response")
        seen_tokens.add(next_token)
    raise WhoopError(f"{name} pagination: exceeded the {max_pages}-page limit", "invalid_response")


def main():
    parser = argparse.ArgumentParser(description="Save the WHOOP OAuth client locally")
    parser.add_argument("--setup", action="store_true", required=True,
                        help="Save Client ID and Secret in a local 0600 file")
    parser.parse_args()
    try:
        setup()
    except (OSError, ValueError) as error:
        parser.exit(1, f"WHOOP setup stopped: {error}\n")


if __name__ == "__main__":
    main()
