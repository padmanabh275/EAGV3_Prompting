"""Five curated example goals for the prefab UI and MCP tools."""

from __future__ import annotations

import json
from typing import Any

EXAMPLE_PROJECTS: list[dict[str, str]] = [
    {
        "title": "Soil moisture alarm",
        "goal": (
            "Battery-powered capacitive soil moisture sensor that sounds an electromagnetic buzzer "
            "when the plant soil is too dry, 3.3V MCU-friendly, INR budget around 1000."
        ),
    },
    {
        "title": "Night light with dusk sensor",
        "goal": (
            "USB-powered warm-white LED night light that turns on automatically in the dark using "
            "a photoresistor (LDR) and a small MOSFET driver; include current limiting and cost in INR."
        ),
    },
    {
        "title": "Desk plant water reminder",
        "goal": (
            "Coin-cell or small LiPo powered circuit that blinks an LED every 24 hours to remind "
            "you to water a desk plant; ultra-low average current and weeks of battery life."
        ),
    },
    {
        "title": "Temperature fan controller",
        "goal": (
            "5V microcontroller reads an I2C temperature sensor and drives a 5V brushless fan "
            "through a MOSFET when temperature exceeds 35°C; include power budget and flyback note."
        ),
    },
    {
        "title": "Simple door-open chime",
        "goal": (
            "Magnetic reed switch on a door triggers a piezo buzzer beep when the door opens; "
            "9V battery powered with a linear regulator to 5V for the buzzer; conservative BOM in INR."
        ),
    },
]


def examples_payload() -> dict[str, Any]:
    return {"examples": EXAMPLE_PROJECTS}


def examples_json() -> str:
    return json.dumps(examples_payload(), indent=2)
