"""Token-authenticated loopback service used only by the desktop QML app."""

from __future__ import annotations

import hmac
import json
import secrets
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


HOST = "127.0.0.1"
PORT = 0
OVERFAST_ROOT = "https://overfast-api.tekrop.fr"
MAX_REQUEST_BYTES = 2_000_000
MAX_RESPONSE_BYTES = 8_000_000


def _reject_constant(_value: str) -> None:
    raise ValueError("Non-finite JSON number")


class _SameOriginRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if (target.scheme, target.netloc) != ("https", "overfast-api.tekrop.fr"):
            raise urllib.error.URLError("Blocked upstream redirect")
        path = unquote(target.path)
        if "\\" in path or ".." in path.split("/") or not (path == "/players" or path.startswith("/players/")):
            raise urllib.error.URLError("Blocked upstream path")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class LocalHelper:
    def __init__(self, user_root: Path) -> None:
        self.state_path = user_root / "data" / "qml_state.json"
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._state_lock = threading.Lock()
        self.token = secrets.token_urlsafe(32)

    @property
    def root(self) -> str:
        server = self._server
        return f"http://{HOST}:{server.server_port}" if server else ""

    def start(self) -> None:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "OverRollHelper"
            sys_version = ""

            def setup(self) -> None:
                super().setup()
                self.connection.settimeout(10)

            def log_message(self, _format: str, *_args: object) -> None:
                return

            def _trusted_request(self) -> bool:
                try:
                    parsed = urlsplit(self.path)
                except ValueError:
                    return False
                return (
                    len(self.headers.get_all("Host", [])) == 1
                    and self.headers.get("Host") == urlsplit(owner.root).netloc
                    and len(self.headers.get_all("Origin", [])) <= 1
                    and self.headers.get("Origin") in (None, "null", owner.root)
                    and not parsed.scheme and not parsed.netloc
                )

            def _authorized(self) -> bool:
                supplied = self.headers.get("X-OverRoll-Token", "")
                return (
                    self._trusted_request()
                    and len(self.headers.get_all("X-OverRoll-Token", [])) == 1
                    and bool(supplied)
                    and hmac.compare_digest(supplied.encode("utf-8"), owner.token.encode("ascii"))
                )

            def _send(self, status: int, payload: object) -> None:
                body = b"" if status == 204 else json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                # QML is loaded from file/qrc (opaque origin). The session token is mandatory.
                self.send_header("Access-Control-Allow-Origin", "null")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-OverRoll-Token")
                self.send_header("Access-Control-Allow-Methods", "GET, PUT, OPTIONS")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def do_OPTIONS(self) -> None:  # noqa: N802
                self._send(204 if self._trusted_request() else 403, {})

            def do_GET(self) -> None:  # noqa: N802
                if not self._authorized():
                    self._send(403, {"error": "Forbidden"})
                    return
                parsed = urlsplit(self.path)
                if parsed.path == "/state":
                    self._send(200, owner._read_state())
                    return
                path = unquote(parsed.path)
                if (len(self.path) <= 2048 and "\\" not in path
                        and ".." not in path.split("/")
                        and (path == "/overfast/players" or path.startswith("/overfast/players/"))):
                    owner._proxy_overfast(self, parsed.path[len("/overfast"):], parsed.query)
                    return
                self._send(404, {"error": "Not found"})

            def do_PUT(self) -> None:  # noqa: N802
                if not self._authorized():
                    self._send(403, {"error": "Forbidden"})
                    return
                if urlsplit(self.path).path != "/state":
                    self._send(404, {"error": "Not found"})
                    return
                if self.headers.get_content_type() != "application/json":
                    self._send(415, {"error": "Expected application/json"})
                    return
                if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1:
                    self._send(400, {"error": "Invalid request framing"})
                    return
                try:
                    length = int(self.headers["Content-Length"])
                    if not 0 < length <= MAX_REQUEST_BYTES:
                        self._send(413, {"error": "Payload too large"})
                        return
                    body = self.rfile.read(length)
                    if len(body) != length:
                        raise ValueError("Incomplete body")
                    payload = json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
                    if not isinstance(payload, dict):
                        raise ValueError("State must be an object")
                    owner._write_state(payload)
                except (ValueError, RecursionError):
                    self._send(400, {"error": "Invalid JSON state"})
                    return
                except OSError:
                    self._send(500, {"error": "Unable to save state"})
                    return
                self._send(200, payload)

        try:
            self._server = ThreadingHTTPServer((HOST, PORT), Handler)
        except OSError:
            self._server = None
            return
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, name="OverRollHelper", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        server = self._server
        self._server = None
        if server is None:
            return
        server.shutdown()
        server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=0.5)
        self._thread = None

    def _read_state(self) -> dict[str, object]:
        try:
            with self._state_lock, self.state_path.open("rb") as stream:
                body = stream.read(MAX_REQUEST_BYTES + 1)
            if len(body) > MAX_REQUEST_BYTES:
                raise ValueError("State too large")
            payload = json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
            if isinstance(payload, dict):
                return payload
        except (OSError, ValueError, RecursionError):
            pass
        return {"version": 1, "profiles": {}}

    def _write_state(self, payload: dict[str, object]) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(body) > MAX_REQUEST_BYTES:
            raise ValueError("State too large")
        with self._state_lock:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode="wb", dir=self.state_path.parent, prefix=".qml-state-", delete=False) as stream:
                    temporary = Path(stream.name)
                    stream.write(body)
                temporary.replace(self.state_path)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)

    @staticmethod
    def _proxy_overfast(handler: BaseHTTPRequestHandler, path: str, query: str) -> None:
        url = OVERFAST_ROOT + path + ("?" + query if query else "")
        request = urllib.request.Request(url, headers={"User-Agent": "OverRoll/2.3.3"})
        try:
            opener = urllib.request.build_opener(_SameOriginRedirect())
            with opener.open(request, timeout=18) as response:
                body = response.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES or response.headers.get_content_type() != "application/json":
                    raise ValueError("Invalid upstream response")
                payload = json.loads(body.decode("utf-8"), parse_constant=_reject_constant)
                handler._send(response.status, payload)
        except urllib.error.HTTPError as exc:
            # Upstream error bodies may contain infrastructure details or HTML.
            handler._send(exc.code if exc.code in (400, 403, 404, 429) else 502, {"error": "Player data unavailable"})
            exc.close()
        except (OSError, ValueError, RecursionError, urllib.error.URLError):
            handler._send(502, {"error": "Player data unavailable"})
