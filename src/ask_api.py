"""Local HTTP API for the prefab UI: ask answers, session, and design start.

Listens on ``127.0.0.1:8765`` by default (``ASK_API_PORT``). When ``run.py`` runs
with the dashboard, it starts this server in the **parent** process and the agent
uses ``--external-ask-server`` so the port is not double-bound.

Endpoints:

- ``POST /api/ask-response`` — ``{"id": "<uuid>", "answer": "<text>"}`` → ``user_response.json``
- ``GET /api/session`` — ``{"running": true|false, "pid": number|null}``
- ``GET /api/examples`` — five curated example projects
- ``POST /api/start-design`` — ``{"goal": "<text>"}`` spawns the agent (requires ``OPENAI_API_KEY``)
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from src.agent_launch import spawn_agent
from src.design_examples import examples_payload

_PREFAB_PUBLIC = Path(__file__).resolve().parent.parent / "prefab" / "public"
_SERVER: ThreadingHTTPServer | None = None
_SERVER_THREAD: threading.Thread | None = None

_AGENT_LOCK = threading.Lock()
_AGENT_PROC: subprocess.Popen[bytes] | None = None

# Shown when someone opens http://127.0.0.1:<ASK_API_PORT>/ in a browser (not the dashboard).
_ROOT_INFO_HTML = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Electronics designer — prefab API</title></head>
<body style="font-family:system-ui,sans-serif;max-width:42rem;margin:2rem;line-height:1.5">
  <h1>Prefab local API</h1>
  <p>This port serves the React dashboard’s <code>/api/*</code> proxy (answers, session, start).
  The UI itself is on
  <a href="http://127.0.0.1:5173/">http://127.0.0.1:5173/</a> (or <strong>5174+</strong> if Vite printed “port in use”).</p>
  <p style="border-left:4px solid #f59e0b;padding-left:1rem;margin:1.25rem 0;color:#444">
  If port 5173 refuses to connect, start Vite: <code>python run.py</code> or <code>cd prefab &amp;&amp; npm run dev</code>.
  </p>
  <p>Endpoints:</p>
  <ul>
    <li><code>GET /api/health</code></li>
    <li><code>GET /api/session</code></li>
    <li><code>GET /api/examples</code></li>
    <li><code>POST /api/start-design</code> — <code>{"goal":"..."}</code> (live mode only)</li>
    <li><code>POST /api/ask-response</code> — Guided flow user answers</li>
  </ul>
</body>
</html>
"""


def write_ask_api_port_file(port: int | None) -> None:
    _PREFAB_PUBLIC.mkdir(parents=True, exist_ok=True)
    (_PREFAB_PUBLIC / "ask_api_port.json").write_text(
        json.dumps({"port": port}),
        encoding="utf-8",
    )


def _write_response(payload: dict) -> None:
    _PREFAB_PUBLIC.mkdir(parents=True, exist_ok=True)
    path = _PREFAB_PUBLIC / "user_response.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _session_state() -> dict:
    global _AGENT_PROC
    with _AGENT_LOCK:
        proc = _AGENT_PROC
        if proc is None:
            return {"running": False, "pid": None}
        rc = proc.poll()
        if rc is not None:
            _AGENT_PROC = None
            return {"running": False, "pid": None, "last_exit_code": rc}
        return {"running": True, "pid": proc.pid}


def _try_start_design(goal: str) -> tuple[int, bytes]:
    global _AGENT_PROC
    if not os.environ.get("OPENAI_API_KEY"):
        body = json.dumps(
            {
                "ok": False,
                "error": "OPENAI_API_KEY is not set. Browser-led runs need live LLM mode, "
                "or use `python run.py` without --from-ui for offline replay.",
            }
        ).encode("utf-8")
        return 400, body
    g = goal.strip()
    if len(g) < 12:
        body = json.dumps({"ok": False, "error": "goal too short; describe the project in a sentence or two."}).encode(
            "utf-8"
        )
        return 400, body
    port = int(os.environ.get("ASK_API_PORT", "8765"))
    with _AGENT_LOCK:
        proc = _AGENT_PROC
        if proc is not None and proc.poll() is None:
            body = json.dumps({"ok": False, "error": "an agent run is already in progress."}).encode("utf-8")
            return 409, body
        try:
            _AGENT_PROC = spawn_agent(
                g,
                frontend_ask=True,
                external_ask_server=True,
                ask_api_port=port,
                extra=None,
            )
        except OSError as exc:
            body = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
            return 500, body
    pid = _AGENT_PROC.pid if _AGENT_PROC is not None else None
    body = json.dumps({"ok": True, "pid": pid}).encode("utf-8")
    return 200, body


def make_handler() -> type[BaseHTTPRequestHandler]:
    class AskHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: object) -> None:
            return

        def _send(self, code: int, body: bytes | None = None, content_type: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            if body is not None:
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body is not None:
                self.wfile.write(body)

        def _read_json_body(self) -> dict | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            raw = self.rfile.read(length) if length else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                return None
            return data if isinstance(data, dict) else None

        def do_OPTIONS(self) -> None:
            self._send(204)

        def do_GET(self) -> None:
            path = urlparse(self.path).path or "/"
            if path == "/api/health":
                self._send(200, b'{"ok":true}')
                return
            if path == "/api/session":
                self._send(200, json.dumps(_session_state()).encode("utf-8"))
                return
            if path == "/api/examples":
                self._send(200, json.dumps(examples_payload()).encode("utf-8"))
                return
            if path == "/":
                body = _ROOT_INFO_HTML.encode("utf-8")
                self._send(200, body, content_type="text/html; charset=utf-8")
                return
            self._send(404, b'{"error":"not found"}')

        def do_POST(self) -> None:
            path = urlparse(self.path).path or "/"
            if path == "/api/ask-response":
                data = self._read_json_body()
                if data is None:
                    self._send(400, b'{"error":"invalid JSON"}')
                    return
                qid = data.get("id")
                answer = data.get("answer")
                if not isinstance(qid, str) or not qid.strip():
                    self._send(400, b'{"error":"missing id"}')
                    return
                if not isinstance(answer, str):
                    self._send(400, b'{"error":"missing answer"}')
                    return
                _write_response({"id": qid.strip(), "answer": answer.strip()})
                self._send(200, b'{"ok":true}')
                return
            if path == "/api/start-design":
                data = self._read_json_body()
                if data is None:
                    self._send(400, b'{"error":"invalid JSON"}')
                    return
                goal = data.get("goal")
                if not isinstance(goal, str):
                    self._send(400, b'{"error":"missing goal"}')
                    return
                code, body = _try_start_design(goal)
                self._send(code, body)
                return
            self._send(404, b'{"error":"not found"}')

    return AskHandler


def start_ask_server_background(port: int | None = None) -> int:
    """Start the API server in a daemon thread. Returns the bound port (default 8765)."""
    global _SERVER, _SERVER_THREAD
    if _SERVER is not None:
        return _SERVER.server_address[1]

    p = port or int(os.environ.get("ASK_API_PORT", "8765"))
    handler = make_handler()
    try:
        _SERVER = ThreadingHTTPServer(("127.0.0.1", p), handler)
    except OSError as exc:
        raise RuntimeError(
            f"Could not bind ask API server to 127.0.0.1:{p} ({exc}). "
            "Set ASK_API_PORT to a free port and match Vite proxy / ask_api_port.json."
        ) from exc

    _SERVER_THREAD = threading.Thread(target=_SERVER.serve_forever, name="prefab-local-api", daemon=True)
    _SERVER_THREAD.start()
    return _SERVER.server_address[1]


def stop_ask_server() -> None:
    global _SERVER, _SERVER_THREAD
    if _SERVER is not None:
        _SERVER.shutdown()
        _SERVER = None
    _SERVER_THREAD = None
