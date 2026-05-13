"""One-command launcher: starts the React prefab UI and runs the agent.

Usage:
    python run.py                                     # auto: live if OPENAI_API_KEY else replay
    python run.py --goal "..."                        # live (requires OPENAI_API_KEY)
    python run.py --goal "..." --replay <path.jsonl>  # explicit replay (no API key needed)
    python run.py --wizard                            # guided questionnaire for non-technical users
    python run.py --no-ui                             # skip the React dev server
    python run.py --no-open                           # don't auto-open the browser
    python run.py --from-ui                           # dashboard + API only; start the agent from the browser

End-to-end (default, with UI):
  1. Load ``.env`` (``OPENAI_API_KEY``, ``ASK_API_PORT``, …).
  2. Start the **prefab local API** in this process (``/api/session``, ``/api/examples``,
     ``/api/start-design``, ``/api/ask-response``) on ``ASK_API_PORT``.
  3. Start Vite on port 5173 with the same ``ASK_API_PORT`` so the ``/api`` proxy matches.
  4. Wait until the dashboard is reachable, print a short banner, open the browser to **5173**.
  5. Start the agent subprocess with ``--frontend-ask --external-ask-server`` (the child does
     not bind the HTTP port; the parent serves it). **Guided flow** receives ASK_USER prompts.
  6. After the agent exits, the dev server keeps running until you press Ctrl-C.

``--from-ui`` skips step 5: you pick one of five example goals (or type your own) in the React
**Project ideas** panel and click **Start design run** (live LLM only; needs ``OPENAI_API_KEY``).
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from dotenv import load_dotenv

from src.design_spec import empty_envelope
from src.tools import push_to_prefab

ROOT = Path(__file__).resolve().parent
PREFAB_DIR = ROOT / "prefab"
DEFAULT_TRANSCRIPT = ROOT / "examples" / "moisture_sensor_transcript.jsonl"
DEFAULT_GOAL = "battery-powered moisture sensor that buzzes when soil is dry"
UI_HOST = "127.0.0.1"
UI_PORT = 5173
UI_PORT_SCAN_MAX = 5190
UI_READY_TIMEOUT_S = 60
UI_LOG_PATH = ROOT / "prefab" / ".ui-dev.log"
BROWSER_OPEN_DELAY_S = 0.35


load_dotenv(ROOT / ".env")


def _start_prefab_local_api(ask_api_port: int) -> None:
    """Bind the prefab HTTP API in the parent process (see ``src.ask_api``)."""
    from src.ask_api import start_ask_server_background, write_ask_api_port_file

    bound = start_ask_server_background(ask_api_port)
    write_ask_api_port_file(bound)
    print(
        f"[run] prefab local API: http://127.0.0.1:{bound}/  "
        f"(examples, start-design, session, ask-response)",
        flush=True,
    )


def _seed_browser_led_placeholder() -> None:
    """Ensure design.json exists so the React shell loads before the first agent run."""
    push_to_prefab(
        design_spec=empty_envelope(
            "Choose a project in the browser (examples or your own text), then click **Start design run**."
        ),
        log_turn=None,
    )
    (ROOT / "prefab" / "public" / "log.jsonl").write_text("", encoding="utf-8")


def _parse_ask_api_port() -> int:
    raw = (os.environ.get("ASK_API_PORT") or "8765").strip()
    try:
        port = int(raw)
    except ValueError as exc:
        raise SystemExit(f"Invalid ASK_API_PORT={raw!r}; use an integer such as 8765.") from exc
    if not (1 <= port <= 65535):
        raise SystemExit(f"ASK_API_PORT out of range: {port}")
    return port


def _port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _vite_dev_server_on(host: str, port: int, timeout: float = 1.0) -> bool:
    """True if this port looks like Vite's dev server (not just any TCP listener)."""
    try:
        with urlopen(f"http://{host}:{port}/", timeout=timeout) as resp:
            body = resp.read(12_000).decode("utf-8", errors="ignore")
    except (URLError, OSError, ValueError):
        return False
    return "@vite/client" in body or "/@vite/" in body or "/@react-refresh" in body


def _parse_vite_port_from_log(text: str) -> int | None:
    """Extract the dev URL port from Vite stdout (ANSI codes are stripped)."""
    stripped = re.sub(r"\x1b\[[0-9;]*m", "", text)
    m = re.search(r"https?://(?:127\.0\.0\.1|localhost):(\d+)(?:/|\s|$)", stripped, flags=re.IGNORECASE)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return None
    return None


def _find_npm() -> str:
    candidate = "npm.cmd" if platform.system() == "Windows" else "npm"
    path = shutil.which(candidate)
    if not path:
        path = shutil.which("npm")
    if not path:
        raise SystemExit(
            "Could not find `npm` on PATH. Install Node.js (https://nodejs.org/) "
            "or pass --no-ui to skip the dashboard."
        )
    return path


def _ensure_node_modules() -> None:
    if (PREFAB_DIR / "node_modules").is_dir():
        return
    print("[run] prefab/node_modules not found; running `npm install` (first run only)...", flush=True)
    subprocess.check_call([_find_npm(), "install"], cwd=PREFAB_DIR)


def _start_ui(*, ask_api_port: int) -> subprocess.Popen[bytes]:
    if _port_open(UI_HOST, UI_PORT, timeout=0.2) and _vite_dev_server_on(UI_HOST, UI_PORT):
        print(f"[run] Vite already responding on port {UI_PORT}; reusing it.", flush=True)
        return None  # type: ignore[return-value]
    if _port_open(UI_HOST, UI_PORT, timeout=0.2):
        print(
            f"[run] port {UI_PORT} is in use by a non-Vite process; starting Vite anyway "
            f"(it will try the next free port — see {UI_LOG_PATH}).",
            flush=True,
        )
    _ensure_node_modules()
    print(f"[run] starting Vite in {PREFAB_DIR} (proxy /api → 127.0.0.1:{ask_api_port})...", flush=True)
    UI_LOG_PATH.write_text("", encoding="utf-8")
    ui_log = UI_LOG_PATH.open("a", encoding="utf-8")
    creationflags = 0
    if platform.system() == "Windows":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    child_env = os.environ.copy()
    child_env["ASK_API_PORT"] = str(ask_api_port)
    proc = subprocess.Popen(
        [_find_npm(), "run", "dev"],
        cwd=PREFAB_DIR,
        stdout=ui_log,
        stderr=subprocess.STDOUT,
        creationflags=creationflags,
        env=child_env,
    )
    return proc


def _read_ui_log_tail(lines: int = 40) -> str:
    if not UI_LOG_PATH.exists():
        return "<no UI log file found>"
    content = UI_LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
    if not content:
        return "<UI log is empty>"
    return "\n".join(content[-lines:])


def _wait_for_ui(proc: subprocess.Popen[bytes] | None) -> tuple[bool, int]:
    """Wait until a Vite dev server is reachable; return (ok, port). Port may differ from ``UI_PORT``."""
    deadline = time.time() + UI_READY_TIMEOUT_S
    logged_alt_port = False
    while time.time() < deadline:
        candidates: list[int] = []
        if UI_LOG_PATH.exists():
            lp = _parse_vite_port_from_log(UI_LOG_PATH.read_text(encoding="utf-8", errors="replace"))
            if lp is not None:
                candidates.append(lp)
        for p in range(UI_PORT, UI_PORT_SCAN_MAX + 1):
            if p not in candidates:
                candidates.append(p)
        for port in candidates:
            if _port_open(UI_HOST, port) and _vite_dev_server_on(UI_HOST, port):
                if port != UI_PORT and not logged_alt_port:
                    print(
                        f"[run] Vite is on port {port} (default {UI_PORT} was busy). "
                        f"Open http://{UI_HOST}:{port}/",
                        flush=True,
                    )
                    logged_alt_port = True
                return True, port
        if proc is not None:
            rc = proc.poll()
            if rc is not None:
                print(f"[run] UI process exited early with code {rc}.", flush=True)
                print("[run] Last UI log lines:", flush=True)
                print(_read_ui_log_tail(), flush=True)
                return False, UI_PORT
        time.sleep(0.5)
    return False, UI_PORT


def _stop_ui(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    print("[run] stopping dev server...", flush=True)
    if platform.system() == "Windows":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except FileNotFoundError:
            proc.terminate()
    else:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _resolve_mode(args: argparse.Namespace) -> tuple[list[str], str]:
    """Decide which mode the agent runs in. Returns (extra_args, mode_label)."""
    if args.replay:
        return ["--replay", args.replay], f"replay {args.replay}"
    if os.environ.get("OPENAI_API_KEY"):
        try:
            import openai  # noqa: F401
        except ImportError:
            if DEFAULT_TRANSCRIPT.exists():
                print(
                    "[run] OPENAI_API_KEY is set but the 'openai' package is not installed; "
                    f"falling back to replay {DEFAULT_TRANSCRIPT.name}. "
                    "Install dependencies with: python -m pip install -r requirements.txt",
                    flush=True,
                )
                return (
                    ["--replay", str(DEFAULT_TRANSCRIPT)],
                    f"replay {DEFAULT_TRANSCRIPT.name} (openai missing)",
                )
            raise SystemExit(
                "OPENAI_API_KEY is set but the 'openai' package is not installed, "
                "and no default transcript exists. Run:\n"
                "  python -m pip install -r requirements.txt\n"
                "Or pass --replay <path.jsonl>."
            )
        return [], f"live OpenAI ({os.environ.get('OPENAI_MODEL', 'gpt-4o-mini')})"
    if DEFAULT_TRANSCRIPT.exists():
        print("[run] OPENAI_API_KEY not set; falling back to recorded transcript.", flush=True)
        return ["--replay", str(DEFAULT_TRANSCRIPT)], f"replay {DEFAULT_TRANSCRIPT.name}"
    raise SystemExit(
        "No OPENAI_API_KEY and no default transcript at examples/moisture_sensor_transcript.jsonl. "
        "Either copy .env.example to .env and fill in the key, or pass --replay."
    )


def _ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{prompt}{suffix}: ").strip()
    return value if value else default


def _wizard_goal(default_goal: str) -> str:
    print("[wizard] Answer these simple questions. Press Enter to accept defaults.\n", flush=True)
    project = _ask("What do you want to build", "A plant moisture monitor")
    use_case = _ask("Where will it be used", "Indoor potted plant")
    alert_style = _ask("How should it alert you", "Buzzer beep")
    sensor_pref = _ask("Preferred sensor type (or leave blank)", "Capacitive moisture sensor")
    power = _ask("Power source preference", "Battery powered")
    battery_pref = _ask("Battery type preference", "18650 Li-ion")
    size_pref = _ask("Size preference", "Small handheld enclosure")
    budget = _ask("Approximate budget (INR)", "1000")
    skill_level = _ask("Your electronics skill level", "Beginner")

    goal = (
        f"Build {project} for {use_case}. "
        f"It should use {power}, preferably {battery_pref}, and alert via {alert_style}. "
        f"Use {sensor_pref}. "
        f"Target budget is about INR {budget} and form factor is {size_pref}. "
        f"Design it for a {skill_level} user with simple assembly steps and conservative part choices."
    )
    print(f"\n[wizard] Generated goal:\n{goal}\n", flush=True)
    confirm = _ask("Use this goal? (y/n)", "y").lower()
    if confirm not in {"y", "yes"}:
        custom = _ask("Paste your final goal text", default_goal)
        return custom
    return goal


def _print_e2e_banner(*, dashboard_url: str, ask_api_port: int, mode: str) -> None:
    line = "-" * 62
    print(f"\n{line}", flush=True)
    print("  End-to-end run", flush=True)
    print(f"  • Dashboard (open this):  {dashboard_url}", flush=True)
    print(
        f"  • Ask API (background only): 127.0.0.1:{ask_api_port} — Guided flow posts here;",
        flush=True,
    )
    print("    do not open that URL for the UI.", flush=True)
    print(f"  • Mode: {mode}", flush=True)
    print(f"{line}\n", flush=True)


def _run_agent(goal: str, extra: list[str], *, ask_api_port: int | None) -> int:
    cmd = [sys.executable, "-m", "src.agent", "--goal", goal, *extra]
    print(f"[run] launching agent:\n      {' '.join(cmd)}\n", flush=True)
    env = os.environ.copy()
    if ask_api_port is not None:
        env["ASK_API_PORT"] = str(ask_api_port)
    return subprocess.call(cmd, cwd=ROOT, env=env)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--goal", default=DEFAULT_GOAL, help=f"Design goal (default: {DEFAULT_GOAL!r})")
    parser.add_argument("--replay", default=None, help="Replay a JSONL transcript instead of calling the LLM.")
    parser.add_argument("--wizard", action="store_true", help="Interactive guided questionnaire for non-technical users.")
    parser.add_argument("--no-ui", action="store_true", help="Do not start the React dev server.")
    parser.add_argument("--no-open", action="store_true", help="Do not auto-open the browser.")
    parser.add_argument(
        "--from-ui",
        action="store_true",
        help="Do not auto-start the agent; use the dashboard **Project ideas** panel and /api/start-design.",
    )
    args = parser.parse_args()

    if args.from_ui and args.no_ui:
        raise SystemExit("--from-ui requires the dashboard (omit --no-ui).")

    if args.wizard:
        args.goal = _wizard_goal(args.goal)

    extra, mode = _resolve_mode(args)
    dashboard_mode = not args.no_ui
    ask_api_port: int | None = _parse_ask_api_port() if dashboard_mode else None

    if dashboard_mode:
        extra = [*extra, "--frontend-ask", "--external-ask-server"]

    if not args.from_ui:
        print(f"[run] goal: {args.goal!r}", flush=True)
        print(f"[run] mode: {mode}", flush=True)
    else:
        print("[run] --from-ui: open the dashboard and start a run from **Project ideas** (live LLM).", flush=True)
        print(f"[run] mode (when you start): {mode}", flush=True)
    if ask_api_port is not None:
        print(f"[run] ASK_API_PORT={ask_api_port} (Vite proxy and agent subprocess use this value)", flush=True)

    ui_proc: subprocess.Popen[bytes] | None = None
    ui_bound_port = UI_PORT
    dashboard_url = f"http://{UI_HOST}:{UI_PORT}/"

    try:
        if dashboard_mode:
            assert ask_api_port is not None
            _start_prefab_local_api(ask_api_port)
            if args.from_ui:
                _seed_browser_led_placeholder()
            ui_proc = _start_ui(ask_api_port=ask_api_port)
            ready, ui_bound_port = _wait_for_ui(ui_proc)
            dashboard_url = f"http://{UI_HOST}:{ui_bound_port}/"
            if not ready:
                print(
                    f"[run] WARNING: no Vite dev server found on ports {UI_PORT}–{UI_PORT_SCAN_MAX} "
                    f"within {UI_READY_TIMEOUT_S}s.",
                    flush=True,
                )
                print(f"[run] See Vite output: {UI_LOG_PATH}", flush=True)
            else:
                _print_e2e_banner(dashboard_url=dashboard_url, ask_api_port=ask_api_port, mode=mode)
                if not args.no_open:
                    print(f"[run] opening browser → {dashboard_url}", flush=True)
                    webbrowser.open(dashboard_url)
                    time.sleep(BROWSER_OPEN_DELAY_S)
                if args.from_ui:
                    print(
                        "[run] Use **Project ideas** at the top of the page to pick an example or enter a goal, "
                        "then **Start design run**. Answer yellow **Ask user** boxes in Guided flow.\n",
                        flush=True,
                    )
                else:
                    print(
                        "[run] starting design agent — keep the dashboard tab focused; "
                        "answer any yellow **Ask user** box in Guided flow (not the terminal).\n",
                        flush=True,
                    )

        if args.from_ui:
            rc = 0
        else:
            rc = _run_agent(args.goal, extra, ask_api_port=ask_api_port)

        if dashboard_mode and ui_proc is not None:
            if args.from_ui:
                print(
                    f"\n[run] Dashboard still live on {dashboard_url} — start more designs from the page "
                    "or press Ctrl-C here to stop Vite.",
                    flush=True,
                )
            else:
                print(
                    "\n[run] Agent finished. Dashboard is still live on "
                    f"{dashboard_url} — press Ctrl-C here to stop Vite.",
                    flush=True,
                )
            try:
                while ui_proc.poll() is None:
                    time.sleep(0.5)
            except KeyboardInterrupt:
                print(flush=True)
        elif dashboard_mode and ui_proc is None:
            print(
                f"\n[run] Agent finished. Vite was already running — leave it up or stop it yourself "
                f"({dashboard_url}).",
                flush=True,
            )
        return rc
    finally:
        _stop_ui(ui_proc)


if __name__ == "__main__":
    raise SystemExit(main())
