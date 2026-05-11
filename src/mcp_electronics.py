"""Model Context Protocol (stdio) server for the DIY Electronics Designer.

Exposes the same *agentic* steps the UI uses: example goals, starting a run,
reading ``design.json`` / ``pending_question.json``, and submitting ASK_USER
answers via ``user_response.json``.

Run from the ``electronics-designer`` directory::

    python -m src.mcp_electronics

**Cursor:** add an MCP server (stdio) with command ``python``, arguments
``-m``, ``src.mcp_electronics``, and working directory set to this repo root.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from src.agent_launch import spawn_agent
from src.design_examples import examples_payload

ROOT = Path(__file__).resolve().parent.parent
_PREFAB_PUBLIC = ROOT / "prefab" / "public"

mcp = FastMCP("DIY Electronics Designer")


@mcp.tool()
def list_example_projects() -> str:
    """Return five curated example project goals (title + goal text) as JSON."""
    return json.dumps(examples_payload(), indent=2)


@mcp.tool()
def start_design_run(goal: str) -> str:
    """Spawn the designer agent in the background (binds its own local ask API on ASK_API_PORT).

    Requires OPENAI_API_KEY for a real LLM run. Returns JSON with ok/pid or an error message.
    """
    if not os.environ.get("OPENAI_API_KEY"):
        return json.dumps(
            {
                "ok": False,
                "error": "OPENAI_API_KEY must be set in the environment for start_design_run.",
            }
        )
    g = (goal or "").strip()
    if len(g) < 12:
        return json.dumps({"ok": False, "error": "goal is too short; use at least one full sentence."})
    try:
        proc = spawn_agent(
            g,
            frontend_ask=True,
            external_ask_server=False,
            ask_api_port=None,
            extra=None,
        )
    except OSError as exc:
        return json.dumps({"ok": False, "error": str(exc)})
    return json.dumps({"ok": True, "pid": proc.pid, "note": "Agent logs to the terminal that launched Cursor."})


@mcp.tool()
def read_design_status() -> str:
    """Read prefab/public/design.json (goal, status, summary, cost)."""
    path = _PREFAB_PUBLIC / "design.json"
    if not path.exists():
        return json.dumps({"error": "design.json not found; start a run first."})
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return json.dumps({"error": f"invalid JSON: {exc}"})
    return json.dumps(data, indent=2)


@mcp.tool()
def read_pending_question() -> str:
    """Read prefab/public/pending_question.json (ASK_USER prompt shown in Guided flow)."""
    path = _PREFAB_PUBLIC / "pending_question.json"
    if not path.exists():
        return json.dumps({"pending": False, "note": "file missing"})
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return json.dumps({"error": f"invalid JSON: {exc}"})
    return json.dumps(data, indent=2)


@mcp.tool()
def submit_user_answer(question_id: str, answer: str) -> str:
    """Write prefab/public/user_response.json for the agent to pick up (same as the browser Submit)."""
    qid = (question_id or "").strip()
    if not qid:
        return json.dumps({"ok": False, "error": "question_id must match pending_question.json id."})
    path = _PREFAB_PUBLIC / "user_response.json"
    _PREFAB_PUBLIC.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"id": qid, "answer": (answer or "").strip()}, indent=2),
        encoding="utf-8",
    )
    return json.dumps({"ok": True, "written": str(path)})


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
