"""Local HTTP bridge used by the "link" tools (Blender, Archicad).

The program runs a tiny server on 127.0.0.1 and opens the LumoraNet tools
panel in the browser with ``#link=<port>&token=<token>``. The panel posts the
same JSON messages the embedded panels use::

    {"type": "lumora.<kind>.<action>", "id": "...", ...payload}
    -> {"type": "lumora.<kind>.<action>.result", "id": "...", "ok": true, "result": ...}
    -> {"type": "...result", "id": "...", "ok": false, "error": "CODE"}

Security:
- binds to 127.0.0.1 only and checks the Host header (DNS rebinding);
- every request needs the random token (constant-time compare);
- the browser Origin must be in the allow list (CORS + Private Network Access);
- request bodies are limited and only ``lumora.<kind>.*`` actions are served.

The program never receives Lumora credentials: files it produces go back to
the panel as base64 or an explicitly negotiated binary GLB. The panel
uploads them with the user's session.
"""

from __future__ import annotations

import hmac
import json
import logging
import queue
import secrets
import threading
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Iterable, Optional
from urllib.parse import urlsplit

log = logging.getLogger("lumora_link")

DEFAULT_WEB_URL = "http://127.0.0.1:4305/tools/"
PORT_RANGE = (48731, 48760)
MAX_BODY = 1024 * 1024

Handler = Callable[[Dict[str, Any]], Any]


class LinkError(Exception):
    """An error with a stable code the panel translates (e.g. ``NO_DOCUMENT``)."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("INVALID_URL")
    if parts.scheme == "http" and parts.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("INVALID_URL")
    default = 443 if parts.scheme == "https" else 80
    port = f":{parts.port}" if parts.port and parts.port != default else ""
    return f"{parts.scheme}://{parts.hostname}{port}"


def panel_url(web_url: str, kind: str, port: int, token: str) -> str:
    """Address of the tools panel for ``kind`` with the link in the fragment (never sent to servers)."""
    origin_of(web_url)  # validates scheme and host
    base = web_url.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    if not base.endswith("/tools"):
        base += "/tools"
    return f"{base}/{kind}/#link={port}&token={token}"


class MainThreadQueue:
    """Runs handlers on the program's main thread (Blender's API is not thread safe).

    The server thread calls :meth:`submit` and waits; the program calls
    :meth:`drain` from its own loop (``bpy.app.timers`` in Blender).
    """

    def __init__(self) -> None:
        self._jobs: "queue.Queue[tuple[Callable[[], Any], Future]]" = queue.Queue()

    def submit(self, fn: Callable[[], Any], timeout: float = 600) -> Any:
        fut: Future = Future()
        self._jobs.put((fn, fut))
        return fut.result(timeout=timeout)

    def drain(self, limit: int = 8) -> int:
        done = 0
        while done < limit:
            try:
                fn, fut = self._jobs.get_nowait()
            except queue.Empty:
                break
            if fut.set_running_or_notify_cancel():
                try:
                    fut.set_result(fn())
                except BaseException as exc:  # handed back to the server thread
                    fut.set_exception(exc)
            done += 1
        return done


class LinkServer:
    """Serves ``POST /lumora`` for one program kind on 127.0.0.1."""

    def __init__(
        self,
        kind: str,
        host_name: str,
        handlers: Dict[str, Handler],
        *,
        web_url: str = DEFAULT_WEB_URL,
        extra_origins: Iterable[str] = (),
        dispatch: Optional[Callable[[Callable[[], Any]], Any]] = None,
        token: Optional[str] = None,
        port_range: tuple = PORT_RANGE,
        max_body: int = MAX_BODY,
    ) -> None:
        self.kind = kind
        self.host_name = host_name
        self.handlers = dict(handlers)
        self.web_url = web_url
        self.origins = {origin_of(web_url)} | {origin_of(o) for o in extra_origins}
        # The local development panel can always connect.
        self.origins |= {"http://127.0.0.1:4305", "http://localhost:4305"}
        # …and the main web app in development (Interiorismo orchestrates Blender).
        self.origins |= {"http://127.0.0.1:4300", "http://localhost:4300"}
        # Only the local Blender development panel needs a second origin
        # for AutoCAD. The deployed panels already share one HTTPS origin.
        self.cad_origins = set()
        if kind == "blender" and origin_of(web_url) in {"http://127.0.0.1:4305", "http://localhost:4305"}:
            self.cad_origins = {"http://127.0.0.1:4302", "http://localhost:4302"}
            self.origins.update(self.cad_origins)
        self.dispatch = dispatch or (lambda fn: fn())
        self.token = token or secrets.token_urlsafe(24)
        self.port_range = port_range
        # Larger only for programs that receive models from Lumora (Blender import).
        self.max_body = max_body
        self.port: Optional[int] = None
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.handlers.setdefault("hello", lambda _m: {"host": self.host_name})

    # -- lifecycle -----------------------------------------------------------
    def start(self) -> int:
        if self._server:
            return self.port  # type: ignore[return-value]
        last: Optional[OSError] = None
        for port in range(self.port_range[0], self.port_range[1] + 1):
            try:
                server = ThreadingHTTPServer(("127.0.0.1", port), self._handler_class())
            except OSError as exc:
                last = exc
                continue
            server.daemon_threads = True
            self._server, self.port = server, port
            self._thread = threading.Thread(target=server.serve_forever, name="lumora-link", daemon=True)
            self._thread.start()
            log.info("Lumora Link for %s on 127.0.0.1:%s", self.kind, port)
            return port
        raise LinkError("PORT_UNAVAILABLE", str(last))

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
        self._server = None
        self._thread = None
        self.port = None

    @property
    def running(self) -> bool:
        return self._server is not None

    def panel_url(self) -> str:
        if not self.port:
            raise LinkError("NOT_RUNNING")
        return panel_url(self.web_url, self.kind, self.port, self.token)

    # -- protocol ------------------------------------------------------------
    def handle(self, message: Dict[str, Any]) -> Dict[str, Any]:
        """Runs one message and returns the reply (also used by tests)."""
        kind_prefix = f"lumora.{self.kind}."
        mtype = message.get("type")
        mid = message.get("id")
        if not isinstance(mtype, str) or not isinstance(mid, str) or not mtype.startswith(kind_prefix):
            return {"type": f"{mtype}.result", "id": mid, "ok": False, "error": "BAD_REQUEST"}
        action = mtype[len(kind_prefix):]
        reply: Dict[str, Any] = {"type": mtype + ".result", "id": mid}
        handler = self.handlers.get(action)
        if handler is None:
            return {**reply, "ok": False, "error": "UNKNOWN_ACTION"}
        try:
            result = self.dispatch(lambda: handler(message))
            return {**reply, "ok": True, "result": result}
        except LinkError as exc:
            return {**reply, "ok": False, "error": exc.code}
        except Exception:  # never leak tracebacks to the browser
            log.exception("Lumora Link action %s failed", action)
            return {**reply, "ok": False, "error": "HOST_ERROR"}

    def _handler_class(self):
        link = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "LumoraLink/1"
            sys_version = ""

            def log_message(self, fmt: str, *args: Any) -> None:  # quiet by default
                log.debug("%s - %s", self.address_string(), fmt % args)

            def _host_ok(self) -> bool:
                host = (self.headers.get("Host") or "").lower()
                return host in (f"127.0.0.1:{link.port}", f"localhost:{link.port}")

            def _origin(self) -> Optional[str]:
                origin = self.headers.get("Origin")
                return origin if origin in link.origins else None

            def _send(self, status: int, body: bytes = b"", origin: Optional[str] = None, extra: Optional[dict] = None,
                      mime: str = "application/json; charset=utf-8") -> None:
                self.send_response(status)
                if origin:
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Vary", "Origin")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                if body:
                    self.send_header("Content-Type", mime)
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def do_OPTIONS(self) -> None:  # CORS + Private Network Access preflight
                origin = self._origin()
                if not self._host_ok() or not origin or self.path != "/lumora":
                    self._send(403)
                    return
                self._send(
                    204,
                    origin=origin,
                    extra={
                        "Access-Control-Allow-Methods": "POST",
                        "Access-Control-Allow-Headers": "Content-Type, X-Lumora-Token",
                        "Access-Control-Allow-Private-Network": "true",
                        "Access-Control-Max-Age": "600",
                    },
                )

            def do_POST(self) -> None:
                origin = self._origin()
                if not self._host_ok() or self.path != "/lumora":
                    self._send(403)
                    return
                if self.headers.get("Origin") and not origin:
                    self._send(403)
                    return
                token = self.headers.get("X-Lumora-Token") or ""
                if not hmac.compare_digest(token.encode(), link.token.encode()):
                    self._send(401, origin=origin)
                    return
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length <= 0 or length > link.max_body:
                    self._send(413, origin=origin)
                    return
                try:
                    message = json.loads(self.rfile.read(length).decode("utf-8"))
                    if not isinstance(message, dict):
                        raise ValueError
                except ValueError:
                    self._send(400, origin=origin)
                    return
                if origin in link.cad_origins and not (
                    message.get("type") == "lumora.blender.hello"
                    or (message.get("type") == "lumora.blender.export" and message.get("format") == "glb"
                        and message.get("transfer") != "interior-glb-v1")
                ):
                    self._send(403, origin=origin)
                    return
                reply = link.handle(message)
                result = reply.get("result")
                binary_export = (message.get("type") == "lumora.blender.export"
                                 and message.get("transfer") == "interior-glb-v1")
                part = message.get("type") == "lumora.blender.glbPart"
                if (binary_export or part) and isinstance(result, dict) and isinstance(result.get("binary"), bytes):
                    # Keep the envelope (including request id) separate from
                    # the payload. JSON escaping keeps the header ASCII-only.
                    fields = ("transferId", "index", "digest") if part else ("name",)
                    envelope = {**reply, "result": {k: result[k] for k in fields}}
                    self._send(200, result["binary"], origin=origin, mime="model/gltf-binary", extra={
                        "X-Lumora-Export": json.dumps(envelope, ensure_ascii=True),
                        "Access-Control-Expose-Headers": "X-Lumora-Export",
                        "X-Content-Type-Options": "nosniff",
                    })
                    return
                self._send(200, json.dumps(reply, ensure_ascii=False).encode("utf-8"), origin=origin)

            def do_GET(self) -> None:
                self._send(404)

        return Handler
