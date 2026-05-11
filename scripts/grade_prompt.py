"""Run the Prompt Evaluation Assistant over the designer system prompt.

Usage:
    OPENAI_API_KEY=sk-... python -m scripts.grade_prompt

Writes the returned JSON verdict to ``rubric_verdict.json`` so the README
can embed it. Prints the verdict and exits with code 0 only if every
boolean flag is ``true``.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

PROMPTS = ROOT / "prompts"
DESIGNER = (PROMPTS / "designer.system.md").read_text(encoding="utf-8")
EVALUATOR = (PROMPTS / "evaluator.system.md").read_text(encoding="utf-8")
VERDICT_PATH = ROOT / "rubric_verdict.json"

BOOLEAN_KEYS = [
    "explicit_reasoning",
    "structured_output",
    "tool_separation",
    "conversation_loop",
    "instructional_framing",
    "internal_self_checks",
    "reasoning_type_awareness",
    "fallbacks",
]


def main() -> int:
    if not os.environ.get("OPENAI_API_KEY"):
        print("ERROR: OPENAI_API_KEY is not set.", file=sys.stderr)
        return 2

    from openai import OpenAI

    model = os.environ.get("RUBRIC_MODEL", "gpt-4o-mini")
    client = OpenAI()
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": EVALUATOR},
            {"role": "user", "content": DESIGNER},
        ],
        temperature=0.0,
        response_format={"type": "json_object"},
    )
    raw = resp.choices[0].message.content or "{}"
    verdict = json.loads(raw)
    VERDICT_PATH.write_text(json.dumps(verdict, indent=2), encoding="utf-8")
    print(json.dumps(verdict, indent=2))

    missing = [k for k in BOOLEAN_KEYS if verdict.get(k) is not True]
    if missing:
        print(f"\nFAIL: criteria not marked true: {missing}", file=sys.stderr)
        return 1
    print("\nPASS: 9/9 criteria.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
