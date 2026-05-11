"""Tool surface exposed to the agent.

All tools are pure Python callables. They take dicts of JSON-serialisable
arguments and return dicts of JSON-serialisable results. Errors are
represented by an ``error`` key in the return value so the agent can route to
the appropriate ``FALLBACK``.

The tools deliberately avoid global state. ``component_db`` and
``price_lookup`` read once at import time from ``src/data/``.
``design_crud`` writes JSON files under ``data/designs/`` (created on demand).
``push_to_prefab`` writes the live UI state files under ``prefab/public/``.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import requests

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DATA_DIR = Path(__file__).resolve().parent / "data"
_DESIGNS_DIR = _PROJECT_ROOT / "data" / "designs"
_PREFAB_PUBLIC = _PROJECT_ROOT / "prefab" / "public"
_USD_TO_INR = float(os.environ.get("USD_TO_INR", "83.5"))

with (_DATA_DIR / "components.json").open("r", encoding="utf-8") as _fh:
    _CATALOGUE: dict[str, list[dict[str, Any]]] = json.load(_fh)

with (_DATA_DIR / "prices_fallback.json").open("r", encoding="utf-8") as _fh:
    _PRICES_CACHED: dict[str, dict[str, Any]] = json.load(_fh)


def _err(msg: str, **extra: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"error": msg}
    out.update(extra)
    return out


def ohms_law(V: float | None = None, I: float | None = None, R: float | None = None) -> dict[str, Any]:
    """Solve V = I * R for the missing variable. Exactly one must be omitted.

    Returns a dict with V, I, R and the resulting power P = V * I, or an
    ``error`` key when the inputs are over- or under-specified, or invalid.
    """
    provided = [x is not None for x in (V, I, R)]
    if sum(provided) != 2:
        return _err(
            "ohms_law requires exactly two of {V, I, R} to be provided.",
            provided={"V": V, "I": I, "R": R},
        )
    try:
        if V is None:
            assert I is not None and R is not None
            if I < 0 or R <= 0:
                return _err("I must be >= 0 and R must be > 0.")
            V = float(I) * float(R)
        elif I is None:
            assert V is not None and R is not None
            if R <= 0:
                return _err("R must be > 0.")
            I = float(V) / float(R)
        else:
            assert V is not None and I is not None
            if I <= 0:
                return _err("I must be > 0 to solve for R.")
            R = float(V) / float(I)
    except ZeroDivisionError:
        return _err("division by zero in ohms_law.")

    P = float(V) * float(I)
    return {"V": float(V), "I": float(I), "R": float(R), "P": P}


def power_budget(branches: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate duty-cycle-weighted average and peak current across branches.

    Each branch dict must have: name (str), V (V, > 0), I_mA (>= 0),
    duty (0..1).
    """
    if not branches:
        return _err("power_budget requires at least one branch.")
    avg = 0.0
    peak = 0.0
    avg_mw = 0.0
    for i, b in enumerate(branches):
        try:
            i_ma = float(b["I_mA"])
            duty = float(b["duty"])
            v = float(b["V"])
        except (KeyError, TypeError, ValueError) as exc:
            return _err(f"branch {i} malformed: {exc}", branch=b)
        if i_ma < 0 or v <= 0 or not (0.0 <= duty <= 1.0):
            return _err(f"branch {i} out of range.", branch=b)
        avg += i_ma * duty
        peak = max(peak, i_ma)
        avg_mw += i_ma * duty * v
    return {"avg_mA": avg, "peak_mA": peak, "avg_mW": avg_mw}


def battery_life(capacity_mAh: float, avg_mA: float, derating: float = 0.8) -> dict[str, Any]:
    """Hours of life = capacity_mAh * derating / avg_mA. Days = hours / 24."""
    if capacity_mAh <= 0:
        return _err("capacity_mAh must be > 0.")
    if avg_mA <= 0:
        return _err("avg_mA must be > 0; nothing to drain the battery.")
    if not (0.0 < derating <= 1.0):
        return _err("derating must be in (0, 1].")
    hours = (float(capacity_mAh) * float(derating)) / float(avg_mA)
    return {"hours": hours, "days": hours / 24.0}


def component_db(category: str, constraints: dict[str, Any] | None = None) -> dict[str, Any]:
    """Query the local catalogue.

    ``category`` is one of: mcus, sensors, outputs, resistors, capacitors,
    transistors, batteries. ``constraints`` is an optional dict of equality
    or {min,max} filters keyed by part field.
    """
    constraints = constraints or {}
    bucket = _CATALOGUE.get(category)
    if bucket is None:
        return _err(
            f"unknown category {category!r}.",
            available=list(_CATALOGUE.keys()),
        )

    def _ok(part: dict[str, Any]) -> bool:
        for key, want in constraints.items():
            have = part.get(key)
            if isinstance(want, dict) and ("min" in want or "max" in want):
                if have is None:
                    return False
                if "min" in want and have < want["min"]:
                    return False
                if "max" in want and have > want["max"]:
                    return False
            else:
                if have != want:
                    return False
        return True

    matches = [p for p in bucket if _ok(p)]
    return {"category": category, "matches": matches, "count": len(matches)}


def price_lookup(part_id: str) -> dict[str, Any]:
    """Live (Octopart-style) price if an API key is configured; cached otherwise.

    For grader / offline use we always fall back to ``prices_fallback.json``
    and report ``source="cached"`` so the agent triggers ``USE_CACHED``.
    """
    api_key = os.environ.get("OCTOPART_API_KEY") or os.environ.get("DESIGNER_PRICE_API_KEY")
    if api_key:
        try:
            resp = requests.get(
                "https://api.octopart.com/v4/rest/parts/search",
                params={"q": part_id, "limit": 1},
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=4,
            )
            if resp.ok:
                payload = resp.json()
                price = (
                    payload.get("results", [{}])[0]
                    .get("item", {})
                    .get("median_price_1000", None)
                )
                if price is not None:
                    return {
                        "part_id": part_id,
                        "price": round(float(price) * _USD_TO_INR, 2),
                        "currency": "INR",
                        "source": "live",
                        "fx": {"base": "USD", "quote": "INR", "rate": _USD_TO_INR},
                    }
        except requests.RequestException:
            pass

    cached = _PRICES_CACHED.get(part_id)
    if cached is None:
        return _err(f"no price information for {part_id!r}.", source="cached")
    return {
        "part_id": part_id,
        "price": float(cached["price"]),
        "currency": cached.get("currency", "INR"),
        "source": "cached",
    }


def design_crud(op: str, key: str | None = None, payload: Any = None) -> dict[str, Any]:
    """Persist or restore design drafts under ``data/designs/``.

    ``op`` is one of read, write, append, delete, list.
    """
    _DESIGNS_DIR.mkdir(parents=True, exist_ok=True)

    if op == "list":
        files = sorted(p.stem for p in _DESIGNS_DIR.glob("*.json"))
        return {"op": "list", "keys": files}

    if not key:
        return _err("`key` is required for op other than `list`.")

    path = _DESIGNS_DIR / f"{key}.json"
    jsonl_path = _DESIGNS_DIR / f"{key}.jsonl"

    if op == "read":
        if not path.exists():
            return _err(f"no design at key {key!r}.")
        return {"op": "read", "key": key, "value": json.loads(path.read_text(encoding="utf-8"))}

    if op == "write":
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return {"op": "write", "key": key, "bytes": path.stat().st_size}

    if op == "append":
        with jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload) + "\n")
        return {"op": "append", "key": key, "bytes": jsonl_path.stat().st_size}

    if op == "delete":
        deleted = 0
        for p in (path, jsonl_path):
            if p.exists():
                p.unlink()
                deleted += 1
        return {"op": "delete", "key": key, "deleted": deleted}

    return _err(f"unknown op {op!r}.")


def push_to_prefab(design_spec: dict[str, Any] | None = None, log_turn: dict[str, Any] | None = None) -> dict[str, Any]:
    """Update the live React prefab UI by writing ``design.json`` / ``log.jsonl``.

    Either argument may be ``None``; that file simply isn't touched on this call.
    """
    _PREFAB_PUBLIC.mkdir(parents=True, exist_ok=True)
    written: list[str] = []

    if design_spec is not None:
        envelope = {
            "updated_at": time.time(),
            "design_spec": design_spec,
        }
        (_PREFAB_PUBLIC / "design.json").write_text(
            json.dumps(envelope, indent=2),
            encoding="utf-8",
        )
        written.append("design.json")

    if log_turn is not None:
        with (_PREFAB_PUBLIC / "log.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(log_turn) + "\n")
        written.append("log.jsonl")

    return {"ok": True, "written": written}


TOOL_REGISTRY: dict[str, Any] = {
    "ohms_law": ohms_law,
    "power_budget": power_budget,
    "battery_life": battery_life,
    "component_db": component_db,
    "price_lookup": price_lookup,
    "design_crud": design_crud,
}


def _coerce_component_db_category(raw: str) -> str | None:
    """Map common LLM phrasing to a valid ``components.json`` top-level bucket."""
    k = raw.strip().lower()
    if k in _CATALOGUE:
        return k
    aliases: dict[str, str] = {
        "sensor": "sensors",
        "mcu": "mcus",
        "microcontroller": "mcus",
        "output": "outputs",
        "actuator": "outputs",
        "buzzer": "outputs",
        "battery": "batteries",
        "resistor": "resistors",
        "capacitor": "capacitors",
        "transistor": "transistors",
        "mosfet": "transistors",
    }
    if k in aliases:
        return aliases[k]
    if any(s in k for s in ("buzz", "piezo", "beep", "speaker", "motor")):
        return "outputs"
    if any(s in k for s in ("led", "rgb")) and "sensor" not in k:
        return "outputs"
    if any(s in k for s in ("moist", "humid", "soil", "dht", "ldr", "photo", "light", "therm", "ntc")):
        return "sensors"
    if any(s in k for s in ("attiny", "atmega", "esp", "arduino", "raspberry")):
        return "mcus"
    if any(s in k for s in ("18650", "li-ion", "liion", "coin cell", "battery pack")):
        return "batteries"
    return None


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Dispatch a tool call by name with a kwargs-style ``args`` dict.

    Returns the tool's result dict, or an error dict if dispatch fails.
    """
    # Small tolerance layer: live LLMs sometimes omit required positional
    # arguments (e.g. component_db(category=...)) and instead stuff hints into
    # `constraints`. We infer a reasonable `category` from those hints so
    # the agent can recover via its own FALLBACK logic rather than looping
    # on repeated tool argument errors.
    if name == "component_db" and isinstance(args, dict):
        args = dict(args)
        cat0 = args.get("category")
        if isinstance(cat0, str) and cat0.strip():
            coerced = _coerce_component_db_category(cat0)
            if coerced is not None:
                args["category"] = coerced

        cat_final = args.get("category")
        if isinstance(cat_final, str) and cat_final in _CATALOGUE and isinstance(args.get("constraints"), dict):
            bucket = _CATALOGUE[cat_final]
            if bucket:
                allowed_keys = set(bucket[0].keys())
                cdict = args["constraints"]
                args["constraints"] = {k: v for k, v in cdict.items() if k in allowed_keys}

        if not args.get("category") and isinstance(args.get("constraints"), dict):
            c = args.get("constraints")
            inferred: str | None = None

            # Direct hints sometimes appear as "type".
            c_type = c.get("type")
            if isinstance(c_type, str):
                t = c_type.lower()
                if "micro" in t and "control" in t:
                    inferred = "mcus"
                elif "moistur" in t or ("sensor" in t):
                    inferred = "sensors"
                elif "buzzer" in t or "led" in t or "output" in t:
                    inferred = "outputs"
                elif "battery" in t:
                    inferred = "batteries"

            # Use catalogue field names.
            if inferred is None:
                if c.get("chemistry") is not None:
                    inferred = "batteries"
                elif c.get("package") is not None:
                    inferred = "mcus"
                elif c.get("category") is not None and isinstance(c.get("category"), str):
                    sc = c.get("category")  # e.g. moisture/humidity/light/buzzer/led
                    if sc in {"moisture", "humidity", "light"}:
                        inferred = "sensors"
                    elif sc in {"buzzer", "led"}:
                        inferred = "outputs"
                elif c.get("r_ohm") is not None:
                    inferred = "resistors"
                elif c.get("c_f") is not None:
                    inferred = "capacitors"
                elif c.get("id_max_a") is not None or c.get("kind") is not None:
                    inferred = "transistors"

            if inferred is not None:
                # Prune constraints to only those keys that exist in our
                # local catalogue objects, otherwise equality filtering can
                # wipe out all results (e.g. LLM passes `features` but our
                # MCU records don't have that field).
                bucket = _CATALOGUE.get(inferred) or []
                allowed_keys = set(bucket[0].keys()) if bucket else set()
                if isinstance(args.get("constraints"), dict) and allowed_keys:
                    pruned = {k: v for (k, v) in args["constraints"].items() if k in allowed_keys}
                else:
                    pruned = {}
                args = {**args, "category": inferred, "constraints": pruned}

    fn = TOOL_REGISTRY.get(name)
    if fn is None:
        return _err(f"unknown tool {name!r}.", available=list(TOOL_REGISTRY.keys()))
    try:
        return fn(**(args or {}))
    except TypeError as exc:
        return _err(f"bad args for {name}: {exc}", args=args)


__all__ = [
    "ohms_law",
    "power_budget",
    "battery_life",
    "component_db",
    "price_lookup",
    "design_crud",
    "push_to_prefab",
    "call_tool",
    "TOOL_REGISTRY",
]
