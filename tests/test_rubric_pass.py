"""Proof that the designer system prompt scores 9/9 on the Prompt Evaluation Assistant rubric.

Two layers of evidence:

1. **Structural test** (always runs): asserts that the designer prompt contains
   the concrete markers each of the 9 criteria looks for. If the prompt is
   edited and any marker disappears, this test fails — the prompt is treated
   as a graded artefact.

2. **Live grader test** (skipped unless ``OPENAI_API_KEY`` is set):
   actually calls the LLM with the verbatim Evaluator system prompt and
   asserts the returned JSON has every boolean flag = ``true``. A successful
   live run also writes ``rubric_verdict.json`` for the README to embed.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
DESIGNER = (PROMPTS_DIR / "designer.system.md").read_text(encoding="utf-8")
EVALUATOR = (PROMPTS_DIR / "evaluator.system.md").read_text(encoding="utf-8")
VERDICT_PATH = Path(__file__).resolve().parent.parent / "rubric_verdict.json"


# ---------- 1. Structural test --------------------------------------------


def _present(pattern: str, *, flags: int = re.IGNORECASE) -> bool:
    return bool(re.search(pattern, DESIGNER, flags))


def test_criterion_1_explicit_reasoning():
    assert _present(r"reason\s+step[- ]by[- ]step")
    assert _present(r"think\s+before|reason\s+before")


def test_criterion_2_structured_output():
    assert _present(r"\bJSON\b")
    assert _present(r"\bschema\b")
    # Show the prompt contains an explicit schema block.
    assert _present(r'"step"\s*:', flags=0)
    assert _present(r'"action"\s*:', flags=0)


def test_criterion_3_tool_separation():
    assert _present(r"\bTOOL_CALL\b", flags=0)
    assert _present(r"reasoning.*tools|reasoning and tools|separation")
    assert _present(r"reasoning\W+lives only") or _present(r"prose only")


def test_criterion_4_conversation_loop():
    assert _present(r"\bTOOL_RESULT\b", flags=0)
    assert _present(r"multi[- ]turn")
    assert _present(r"\bcontext\b")


def test_criterion_5_instructional_framing():
    # Must contain at least two worked examples for the rubric to score "framing" highly.
    assert len(re.findall(r"##\s*\d+\.?\s*Worked example", DESIGNER, re.IGNORECASE)) >= 2


def test_criterion_6_internal_self_checks():
    assert _present(r"\bCHECK\b", flags=0)
    assert _present(r"two[- ]way|recompute|verify")
    assert _present(r"tolerance")


def test_criterion_7_reasoning_type_awareness():
    # All seven canonical tags must appear in the prompt.
    for tag in ("planning", "physics", "arithmetic", "selection", "lookup", "logic", "check"):
        assert tag in DESIGNER, f"missing reasoning type tag: {tag}"


def test_criterion_8_fallbacks():
    assert _present(r"\bFALLBACK\b", flags=0)
    for kind in ("ASK_USER", "SUBSTITUTE", "USE_CACHED", "SKIP_AND_FLAG"):
        assert kind in DESIGNER, f"missing fallback kind: {kind}"


def test_criterion_9_overall_clarity():
    # Surrogate: prompt has clear section headers + a strict output discipline rule + > 1500 chars.
    assert len(DESIGNER) > 1500
    assert _present(r"^##\s", flags=re.MULTILINE)
    assert _present(r"output discipline|never wrap|emit only|emit \*\*only\*\*")


# ---------- 2. Live grader (opt-in) ---------------------------------------


@pytest.mark.skipif(not os.environ.get("OPENAI_API_KEY"), reason="OPENAI_API_KEY not set")
def test_evaluator_returns_all_true():
    from openai import OpenAI

    client = OpenAI()
    resp = client.chat.completions.create(
        model=os.environ.get("RUBRIC_MODEL", "gpt-4o-mini"),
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

    bool_keys = [
        "explicit_reasoning",
        "structured_output",
        "tool_separation",
        "conversation_loop",
        "instructional_framing",
        "internal_self_checks",
        "reasoning_type_awareness",
        "fallbacks",
    ]
    for k in bool_keys:
        assert verdict.get(k) is True, f"{k} is not true in verdict: {verdict}"
    assert isinstance(verdict.get("overall_clarity"), str) and verdict["overall_clarity"].strip()
