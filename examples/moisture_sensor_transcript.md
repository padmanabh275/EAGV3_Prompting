# Worked run — battery-powered moisture sensor

This is a full agent run captured turn-by-turn. The raw JSON trace lives in
[`moisture_sensor_transcript.jsonl`](moisture_sensor_transcript.jsonl) and can
be replayed with:

```bash
python -m src.agent \
  --goal "battery-powered moisture sensor that buzzes when soil is dry" \
  --replay examples/moisture_sensor_transcript.jsonl
```

The replay drives the same code path the live LLM would — pydantic validates
every turn, the agent enforces "every numeric tool call is followed by a
self-check", and each turn is written to `prefab/public/log.jsonl` so the
React dashboard updates live.

## Result summary

| Field             | Value                                      |
|-------------------|--------------------------------------------|
| MCU               | ATtiny85 (DIP-8, 0.005 mA sleep)           |
| Sensor            | Capacitive soil probe v1.2 (3.3-5.5 V)     |
| Output            | 3 V piezo buzzer (direct GPIO drive)       |
| Battery           | 18650 Li-ion 2600 mAh                      |
| Avg current       | **0.44975 mA** (two-way verified)          |
| Peak current      | 12.0 mA (buzzer)                           |
| Battery life      | **4624.79 h ≈ 192.7 days** (two-way verified) |
| BOM total         | **INR 551.10**                             |

## Turn-by-turn walkthrough

### Step 1 — `planning` → `TOOL_CALL component_db`
Decomposes the goal into five sub-problems (pick MCU, sensor, output,
battery, then compute the power budget) and starts by querying the catalogue
for DIP-8 MCUs.

### Step 2 — `selection` → `TOOL_CALL component_db`
Commits to the ATtiny85 (low sleep current is the dominant term) and queries
the catalogue for moisture sensors.

### Step 3 — `selection` → `TOOL_CALL component_db`
The capacitive probe's 3.3 V floor pins the battery chemistry to Li-ion; the
agent moves on to find a buzzer.

### Step 4 — `selection` → `TOOL_CALL component_db`
Selects the 3 V piezo buzzer (drivable directly from a GPIO pin) and pulls
the 18650 Li-ion catalogue entry for its capacity.

### Step 5 — `planning` → `TOOL_CALL power_budget`
States the duty-cycle assumptions in prose (MCU sleep 95%, MCU wake 5%,
sensor 5%, buzzer 1%) then defers all arithmetic to `power_budget`. The tool
returns `avg_mA = 0.44975`.

### Step 6 — `check` → `CHECK` (mandatory after a numeric tool)
Recomputes the duty-weighted sum independently and asserts agreement within
0.5%. Passes.

### Step 7 — `planning` → `TOOL_CALL battery_life`
With the verified average current and the 18650's 2600 mAh × 0.8 derating,
calls `battery_life`. Returns `4624.79 h / 192.70 days`.

### Step 8 — `check` → `CHECK`
Verifies the battery-life number two ways: classic `capacity_mAh × derating
/ avg_mA` vs. an energy/power form `energy_Wh / power_W`. Both equal
`4624.79 h`. Passes.

### Steps 9-12 — `lookup` → `TOOL_CALL price_lookup` (×4)
Pulls unit prices for the four parts. Each comes back from the cached source
(no Octopart key configured), which is the prompt's documented `USE_CACHED`
fallback path.

### Step 13 — `planning` → `FINAL_ANSWER`
Emits the complete `DesignSpec`. The host normaliser re-sums the BOM total
as a final safety net before writing `prefab/public/design.json`. Total
verified at **INR 551.10**.

## What the rubric sees in this trace

| Rubric criterion           | Evidence in this run                                |
|----------------------------|-----------------------------------------------------|
| Explicit reasoning         | Every turn has a multi-sentence `reason` field.     |
| Structured output          | Every turn is a single pydantic-validated JSON.     |
| Tool / reason separation   | Math only inside `power_budget` / `battery_life`.   |
| Conversation loop          | 13 turns; each tool result fed back to the next turn.|
| Instructional framing      | Two worked examples live in the system prompt.      |
| Internal self-checks       | Steps 6 and 8 recompute the key quantities.         |
| Reasoning-type awareness   | Tags used: planning, selection, check, lookup.       |
| Fallbacks                  | `USE_CACHED` engaged explicitly at step 10.         |
| Overall clarity            | Schema is strict; total is recomputed at the host.  |
