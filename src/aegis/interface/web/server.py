"""Local JSON API + static page server for the Aegis web UI.

Bound to 127.0.0.1 only. Every route wraps the same AegisEngine the
terminal and desktop use; nothing here reasons or remembers.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STATIC = Path(__file__).parent / "static"


def serialize_event(kind, payload):
    if kind == "tool":
        return {
            "kind": "tool",
            "tool": {
                "name": payload.tool_name,
                "summary": payload.summary,
                "details": payload.details,
                "success": payload.success,
                "changed": payload.changed,
            },
        }
    return {"kind": kind, "text": payload}


class AegisHandler(BaseHTTPRequestHandler):

    def log_message(self, *args):
        pass  # quiet

    # -- helpers -------------------------------------------------------

    def _send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, content_type):
        try:
            body = path.read_bytes()
        except OSError:
            self.send_error(404)
            return

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0))

        if not length:
            return {}

        raw = self.rfile.read(length)

        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}

    @property
    def engine(self):
        return self.server.engine

    # -- routing -------------------------------------------------------

    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            self._send_file(STATIC / "index.html", "text/html")
            return

        if self.path == "/api/state":
            self._handle_state()
            return

        if self.path == "/api/health":
            self._handle_health()
            return

        if self.path.startswith("/api/why?"):
            self._handle_why()
            return

        self.send_error(404)

    def do_POST(self):
        if self.path == "/api/send":
            self._handle_send()
            return

        if self.path == "/api/provider":
            self._handle_provider()
            return

        if self.path == "/api/reflect":
            self._handle_reflect()
            return

        if self.path == "/api/workspace":
            self._handle_workspace()
            return

        self.send_error(404)

    # -- handlers ------------------------------------------------------

    def _handle_state(self):
        try:
            engine = self.engine
            snapshot = engine.snapshot()
            rhythm = engine.rhythm_status()
            cfg = engine.session.config
            config = cfg.data.get("rhythm", {})

            self._send_json(
                {
                    "meta": {
                        "owner": cfg.owner,
                        "mission": cfg.mission,
                        "version": cfg.version,
                    },
                    "snapshot": snapshot,
                    "rhythm": rhythm,
                    "rhythm_config": {
                        "idle_after": config.get("idle_after", 120),
                        "sleep_after": config.get("sleep_after", 900),
                    },
                    "goals": engine.goals(),
                    "decisions": engine.decisions(8),
                    "episodes": engine.episodes(8),
                    "providers": engine.providers(),
                }
            )
        except Exception as error:  # noqa: BLE001
            self._send_json({"error": str(error)}, status=500)

    def _handle_health(self):
        from aegis.interface.web.health import system_health

        try:
            self._send_json(system_health(self.engine))
        except Exception as error:  # noqa: BLE001
            self._send_json({"error": str(error)}, status=500)

    def _handle_send(self):
        message = self._read_json().get("message", "").strip()

        if not message:
            self._send_json({"events": []})
            return

        try:
            result = self.engine.send(message)
            self._send_json(
                {
                    "events": [
                        serialize_event(kind, payload)
                        for kind, payload in result.events
                    ],
                    "is_command": result.is_command,
                }
            )
        except Exception as error:  # noqa: BLE001
            self._send_json(
                {
                    "events": [
                        {
                            "kind": "notice",
                            "text": f"Error: {error}",
                        }
                    ]
                },
                status=200,
            )

    def _handle_provider(self):
        name = self._read_json().get("provider", "")

        try:
            self.engine.set_provider(name)
            self._send_json({"ok": True})
        except Exception as error:  # noqa: BLE001
            self._send_json({"ok": False, "error": str(error)})

    def _handle_workspace(self):
        """Set the active working directory. The engine validates the
        grant (denylisted system roots refused) — the web UI is just
        another face on the same rule."""
        path = self._read_json().get("path", "").strip()

        if not path:
            self._send_json({"ok": False, "error": "No path given."})
            return

        try:
            resolved = self.engine.set_workspace(path)
            self._send_json({"ok": True, "workspace": str(resolved)})
        except Exception as error:  # noqa: BLE001
            self._send_json({"ok": False, "error": str(error)})

    def _handle_reflect(self):
        try:
            events = self.engine.reflect()
            self._send_json(
                {
                    "events": [
                        serialize_event(kind, payload)
                        for kind, payload in events
                    ]
                }
            )
        except Exception as error:  # noqa: BLE001
            self._send_json({"error": str(error)}, status=500)

    def _handle_why(self):
        from urllib.parse import parse_qs, urlparse

        query = parse_qs(urlparse(self.path).query)
        title = query.get("title", [""])[0]

        explanation = self.engine.explain_belief(title)
        self._send_json({"belief": explanation})


def build_server(engine, host="127.0.0.1", port=8765):
    """Return a running-capable server, trying a few ports if busy."""
    last_error = None

    for candidate in range(port, port + 12):
        try:
            server = ThreadingHTTPServer((host, candidate), AegisHandler)
            server.engine = engine
            return server, candidate
        except OSError as error:
            last_error = error
            continue

    raise RuntimeError(f"No free port near {port}: {last_error}")
