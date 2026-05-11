"""Schema contract tests for the agent's JSON turn format."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.schema import Turn


def _tool_call_turn() -> dict:
    return {
        "step": 1,
        "type": "planning",
        "reason": "I need to size a series resistor for a single red LED so I will call ohms_law.",
        "action": {
            "kind": "TOOL_CALL",
            "tool": "ohms_law",
            "args": {"V": 3.0, "I": 0.01},
            "expect": "R near 300 ohm with low dissipation.",
        },
    }


def _check_turn() -> dict:
    return {
        "step": 2,
        "type": "check",
        "reason": "I will verify the resistor value two ways: V = I*R and Vsupply - Vf_LED.",
        "action": {
            "kind": "CHECK",
            "claim": "R = 300 ohm drops 3.0 V at 10 mA",
            "method_a": {"formula": "V = I*R", "value": 3.0, "units": "V"},
            "method_b": {"formula": "Vsupply - Vf", "value": 3.0, "units": "V"},
            "tolerance_pct": 1.0,
            "passed": True,
        },
    }


def _final_turn() -> dict:
    return {
        "step": 3,
        "type": "planning",
        "reason": "All checks have passed; I now emit the FINAL_ANSWER carrying the BOM and schematic.",
        "action": {
            "kind": "FINAL_ANSWER",
            "design_spec": {
                "goal": "Drive a red LED at 10 mA from a 5 V supply",
                "summary": "Series 300 ohm resistor with a red LED on a 5 V rail.",
                "bom": [
                    {"ref": "R1", "part_id": "RES-300R-1/4W", "qty": 1, "unit_price": 4.18, "currency": "INR"},
                    {"ref": "D1", "part_id": "LED-RED-5MM", "qty": 1, "unit_price": 8.35, "currency": "INR"},
                ],
                "schematic": {
                    "nodes": [
                        {"id": "VCC", "kind": "rail", "label": "+5V"},
                        {"id": "R1", "kind": "resistor", "label": "300R"},
                        {"id": "D1", "kind": "led", "label": "Red LED"},
                        {"id": "GND", "kind": "rail", "label": "GND"},
                    ],
                    "edges": [
                        {"from": "VCC", "to": "R1.a"},
                        {"from": "R1.b", "to": "D1.a"},
                        {"from": "D1.k", "to": "GND"},
                    ],
                },
                "power": {
                    "branches": [{"name": "LED", "V": 5.0, "I_mA": 10.0, "duty": 1.0}],
                    "avg_mA": 10.0,
                    "peak_mA": 10.0,
                },
                "battery": None,
                "cost_total": 12.53,
                "currency": "INR",
            },
        },
    }


def test_tool_call_turn_validates():
    turn = Turn.model_validate(_tool_call_turn())
    assert turn.action.kind == "TOOL_CALL"
    assert turn.action.tool == "ohms_law"


def test_check_turn_validates():
    turn = Turn.model_validate(_check_turn())
    assert turn.action.kind == "CHECK"
    assert turn.action.method_a.value == 3.0


def test_final_answer_round_trip():
    turn = Turn.model_validate(_final_turn())
    spec = turn.action.design_spec
    assert spec.cost_total == pytest.approx(12.53)
    assert spec.power.avg_mA == 10.0


def test_fallback_ask_user_requires_question():
    payload = {
        "step": 1,
        "type": "planning",
        "reason": "The requirements are too vague to start designing so I emit ASK_USER.",
        "action": {
            "kind": "FALLBACK",
            "fallback_type": "ASK_USER",
            "reason_for_fallback": "Missing power source and notification target.",
        },
    }
    with pytest.raises(ValidationError):
        Turn.model_validate(payload)


def test_reason_rejects_code_fences():
    payload = _tool_call_turn()
    payload["reason"] = "Use ```python``` to compute things"
    with pytest.raises(ValidationError):
        Turn.model_validate(payload)


def test_unknown_tool_rejected():
    payload = _tool_call_turn()
    payload["action"]["tool"] = "wolfram_eval"
    with pytest.raises(ValidationError):
        Turn.model_validate(payload)


def test_reasoning_type_constrained():
    payload = _tool_call_turn()
    payload["type"] = "freestyle"
    with pytest.raises(ValidationError):
        Turn.model_validate(payload)


def test_parse_turn_coerces_flat_fallback():
    """LLMs sometimes put FALLBACK at the top level; the driver normalizes it."""
    from src.agent import parse_turn

    raw = r"""{
  "step": 2,
  "type": "FALLBACK",
  "fallback_type": "ASK_USER",
  "reason_for_fallback": "The component lookup failed due to incorrect arguments.",
  "ask": "Could you specify the type of moisture sensor you prefer?"
}"""
    turn = parse_turn(raw)
    assert turn.type == "planning"
    assert turn.action.kind == "FALLBACK"
    assert turn.action.fallback_type == "ASK_USER"
    assert turn.action.ask is not None
    assert len(turn.reason) >= 20


def test_parse_turn_coerces_lowercase_flat_fallback():
    """Some models emit ``type: \"fallback\"`` instead of ``FALLBACK``."""
    from src.agent import parse_turn

    raw = r"""{
  "step": 2,
  "type": "fallback",
  "fallback_type": "ASK_USER",
  "reason_for_fallback": "No MCUs matched the bogus filter.",
  "ask": "Prefer 3.3V or 5V logic for the MCU?"
}"""
    turn = parse_turn(raw)
    assert turn.type == "planning"
    assert turn.action.kind == "FALLBACK"
    assert turn.action.fallback_type == "ASK_USER"


def test_parse_turn_coerces_flat_tool_call():
    from src.agent import parse_turn

    raw = r"""{
  "step": 1,
  "type": "lookup",
  "reason": "I need to query the catalogue for MCUs before selecting a part.",
  "tool": "component_db",
  "args": {"category": "mcus"},
  "expect": "A list of MCU records."
}"""
    turn = parse_turn(raw)
    assert turn.type == "lookup"
    assert turn.action.kind == "TOOL_CALL"
    assert turn.action.tool == "component_db"
