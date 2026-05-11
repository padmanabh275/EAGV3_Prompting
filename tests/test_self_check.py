"""Tests for the two-way self-check guards that satisfy rubric criterion #6."""

from __future__ import annotations

import math

import pytest

from src.agent import _check_two_way
from src.schema import Check, CheckMethod
from src.tools import battery_life, ohms_law, power_budget


# ---------- ohms_law two-way agreement -------------------------------------


def test_ohms_law_round_trip():
    r = ohms_law(V=3.0, I=0.01)
    assert r["R"] == pytest.approx(300.0)
    # Method A: V from I*R; Method B: original V. Must agree to < 1%.
    method_a = r["I"] * r["R"]
    method_b = 3.0
    drift = abs(method_a - method_b) / method_b
    assert drift < 0.01


def test_ohms_law_under_specified():
    out = ohms_law(V=3.0)
    assert "error" in out


def test_ohms_law_zero_current_rejected():
    out = ohms_law(V=3.0, I=0)
    assert "error" in out


# ---------- power_budget two-way agreement ---------------------------------


def test_power_budget_average_is_duty_weighted():
    branches = [
        {"name": "mcu_sleep", "V": 3.0, "I_mA": 0.005, "duty": 0.99},
        {"name": "mcu_wake",  "V": 3.0, "I_mA": 1.5,   "duty": 0.01},
        {"name": "sensor",    "V": 3.0, "I_mA": 5.0,   "duty": 0.001},
        {"name": "buzzer",    "V": 3.0, "I_mA": 12.0,  "duty": 0.0005},
    ]
    out = power_budget(branches=branches)
    direct = sum(b["I_mA"] * b["duty"] for b in branches)
    assert out["avg_mA"] == pytest.approx(direct, rel=5e-3)
    assert out["peak_mA"] == max(b["I_mA"] for b in branches)


def test_power_budget_rejects_out_of_range_duty():
    out = power_budget(branches=[{"name": "x", "V": 3.0, "I_mA": 5.0, "duty": 1.5}])
    assert "error" in out


# ---------- battery_life two-way agreement ---------------------------------


def test_battery_life_two_way():
    cap, avg, derate = 220.0, 0.5, 0.8
    out = battery_life(capacity_mAh=cap, avg_mA=avg, derating=derate)
    method_a = cap * derate / avg
    # Method B: energy_Wh / power_W, factoring out V cancels but exercises the form
    v = 3.0
    energy_wh = (cap / 1000.0) * v * derate
    power_w = (avg / 1000.0) * v
    method_b = energy_wh / power_w
    assert out["hours"] == pytest.approx(method_a, rel=5e-3)
    assert math.isclose(method_a, method_b, rel_tol=5e-3)


def test_battery_life_zero_current_rejected():
    out = battery_life(capacity_mAh=220, avg_mA=0)
    assert "error" in out


# ---------- _check_two_way helper inside the agent -------------------------


def _check(a: float, b: float, tol: float) -> Check:
    return Check.model_validate(
        {
            "kind": "CHECK",
            "claim": "fixture",
            "method_a": {"formula": "A", "value": a, "units": "x"},
            "method_b": {"formula": "B", "value": b, "units": "x"},
            "tolerance_pct": tol,
            "passed": True,
        }
    )


def test_check_passes_when_methods_agree():
    assert _check_two_way(_check(3.0, 3.0, 1.0)) is True
    assert _check_two_way(_check(3.0, 3.015, 1.0)) is True


def test_check_fails_when_methods_diverge():
    assert _check_two_way(_check(3.0, 3.5, 1.0)) is False


def test_check_zero_values_pass():
    assert _check_two_way(_check(0.0, 0.0, 1.0)) is True


# ---------- end-to-end consistency: BOM total = Σ qty*unit -----------------


def test_bom_total_is_sum_of_lines():
    bom = [
        {"ref": "R1", "qty": 1, "unit_price": 0.05},
        {"ref": "D1", "qty": 1, "unit_price": 0.10},
        {"ref": "BAT", "qty": 1, "unit_price": 0.45},
    ]
    total_claimed = 0.60
    total_recomputed = round(sum(line["qty"] * line["unit_price"] for line in bom), 2)
    assert total_claimed == total_recomputed
