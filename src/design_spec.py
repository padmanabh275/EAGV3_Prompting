"""Helpers that assemble the DesignSpec payload consumed by the React prefab UI.

This module is intentionally thin: the agent decides the *content* of the
design, this module just normalises it (e.g. fills in derived totals,
guarantees ordering) before it is written to ``prefab/public/design.json``.
"""

from __future__ import annotations

from typing import Any


def normalize_design_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Return a copy with cost_total re-summed from the BOM, for safety.

    The agent has already self-checked the totals; this is a final belt-and-
    braces pass so the UI never displays an inconsistent number.
    """
    out = dict(spec)
    bom = out.get("bom", [])
    if bom:
        recomputed = round(sum(float(line["qty"]) * float(line["unit_price"]) for line in bom), 2)
        out["cost_total"] = recomputed
    return out


def empty_envelope(goal: str) -> dict[str, Any]:
    """Initial design.json contents shown by the UI before the first FINAL_ANSWER."""
    return {
        "goal": goal,
        "summary": "Design in progress...",
        "bom": [],
        "schematic": {"nodes": [], "edges": []},
        "power": {"branches": [], "avg_mA": 0.0, "peak_mA": 0.0},
        "battery": None,
        "cost_total": 0.0,
        "currency": "INR",
        "status": "in_progress",
    }
