"""Spawn the designer agent subprocess (used by prefab HTTP API and MCP)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def replay_args_if_no_api_key() -> list[str]:
    if os.environ.get("OPENAI_API_KEY"):
        return []
    transcript = ROOT / "examples" / "moisture_sensor_transcript.jsonl"
    if transcript.exists():
        return ["--replay", str(transcript)]
    return []


def build_agent_command(
    goal: str,
    *,
    frontend_ask: bool,
    external_ask_server: bool,
    extra: list[str] | None = None,
) -> list[str]:
    cmd = [sys.executable, "-m", "src.agent", "--goal", goal]
    if extra:
        cmd.extend(extra)
    if frontend_ask:
        cmd.append("--frontend-ask")
    if external_ask_server:
        cmd.append("--external-ask-server")
    cmd.extend(replay_args_if_no_api_key())
    return cmd


def spawn_agent(
    goal: str,
    *,
    frontend_ask: bool,
    external_ask_server: bool,
    ask_api_port: int | None,
    extra: list[str] | None = None,
) -> subprocess.Popen[bytes]:
    cmd = build_agent_command(
        goal,
        frontend_ask=frontend_ask,
        external_ask_server=external_ask_server,
        extra=extra,
    )
    env = os.environ.copy()
    if ask_api_port is not None:
        env["ASK_API_PORT"] = str(ask_api_port)
    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    return subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        env=env,
        stdout=None,
        stderr=None,
        creationflags=creationflags,
    )
