"""Tool argument inference tests.

Live LLMs occasionally omit required tool arguments. The tools layer should
remain permissive enough that the agent can continue rather than looping.
"""

from __future__ import annotations

from src.tools import call_tool


def test_component_db_infers_mcus_from_constraints_type() -> None:
    out = call_tool(
        "component_db",
        {
            "constraints": {
                "type": "microcontroller",
                "features": ["Bluetooth", "low power"],
                "budget": 3500,
            }
        },
    )
    assert "error" not in out
    assert out["category"] == "mcus"
    assert out["count"] >= 1


def test_component_db_infers_sensors_from_constraints_category() -> None:
    out = call_tool("component_db", {"constraints": {"category": "moisture"}})
    assert "error" not in out
    assert out["category"] == "sensors"
    assert out["count"] >= 1


def test_component_db_prunes_unknown_constraint_keys() -> None:
    """Keys like ``voltage`` are not catalogue fields; prune so we still return rows."""
    out = call_tool("component_db", {"category": "mcus", "constraints": {"voltage": "3.3V"}})
    assert "error" not in out
    assert out["category"] == "mcus"
    assert out["count"] >= 1


def test_component_db_coerces_wrong_category_string() -> None:
    """LLMs sometimes pass a prose ``category``; map it to a valid bucket."""
    out = call_tool("component_db", {"category": "capacitive soil moisture sensor", "constraints": {}})
    assert "error" not in out
    assert out["category"] == "sensors"
    assert out["count"] >= 1

    out2 = call_tool("component_db", {"category": "electromagnetic buzzer", "constraints": {}})
    assert "error" not in out2
    assert out2["category"] == "outputs"

