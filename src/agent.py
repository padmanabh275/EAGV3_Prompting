"""Driver for the DIY Electronics Project Designer agent.

The agent prompt (`prompts/designer.system.md`) defines a strict JSON turn
protocol. This driver:

1. Sends the system prompt + the user goal to the LLM.
2. Validates each returned turn with the pydantic ``Turn`` model.
3. Executes ``TOOL_CALL`` actions via ``src.tools.call_tool`` and feeds the
   result back as a ``TOOL_RESULT`` user message.
4. Records ``CHECK`` outcomes; a failing or inconsistent CHECK triggers a
   ``CHECK_REJECTION`` user message so the model can self-correct (bounded
   retries). If the model emits a new ``TOOL_CALL`` before the required
   ``CHECK`` for the last numeric tool, the host sends a reminder instead of
   crashing.
5. On ``FINAL_ANSWER`` writes the design to the prefab UI and stops.
6. On ``FALLBACK`` it either stops, or for ``ASK_USER`` it can collect a
   human response from stdin **or** from the prefab UI (``--frontend-ask``:
   writes ``pending_question.json`` and polls ``user_response.json`` while a
   tiny local API accepts POSTs from the browser).

A `--replay <path.jsonl>` mode lets you run the same loop offline against a
pre-recorded transcript. This is what the example trace uses, so the
assignment is fully runnable without any API key.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Iterable

from dotenv import load_dotenv
from pydantic import ValidationError

from src.design_spec import empty_envelope, normalize_design_spec
from src.schema import Check, Fallback, FinalAnswer, ToolCall, Turn
from src.ask_api import start_ask_server_background, write_ask_api_port_file
from src.tools import call_tool, push_to_prefab

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "designer.system.md"
PREFAB_PUBLIC = Path(__file__).resolve().parent.parent / "prefab" / "public"
MAX_TURNS = 64
MAX_CHECK_REJECTIONS = 12

NUMERIC_TOOLS = {"ohms_law", "power_budget", "battery_life"}


class AgentError(RuntimeError):
    """Raised when the agent's transcript violates an invariant."""


def load_system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def _print_turn(turn: Turn) -> None:
    print(f"\n=== step {turn.step}  type={turn.type}  action={turn.action.kind} ===")
    print(f"reason: {turn.reason}")
    if isinstance(turn.action, ToolCall):
        print(f"  TOOL_CALL {turn.action.tool} args={json.dumps(turn.action.args)}")
        print(f"  expect:   {turn.action.expect}")
    elif isinstance(turn.action, Check):
        a, b = turn.action.method_a, turn.action.method_b
        ok = "PASS" if turn.action.passed else "FAIL"
        print(f"  CHECK [{ok}] {turn.action.claim}")
        print(f"    A: {a.formula} = {a.value} {a.units}")
        print(f"    B: {b.formula} = {b.value} {b.units}  (tol {turn.action.tolerance_pct}%)")
    elif isinstance(turn.action, FinalAnswer):
        spec = turn.action.design_spec
        print(f"  FINAL_ANSWER cost_total={spec.cost_total} {spec.currency} "
              f"avg_mA={spec.power.avg_mA} life_h={spec.battery.life_hours if spec.battery else None}")
    elif isinstance(turn.action, Fallback):
        print(f"  FALLBACK {turn.action.fallback_type}: {turn.action.reason_for_fallback}")
        if turn.action.ask:
            print(f"    ask: {turn.action.ask}")


def _normalize_turn_dict(obj: dict[str, Any]) -> dict[str, Any]:
    """Coerce common LLM mistakes into the canonical Turn schema.

    Models sometimes emit ``type: "FALLBACK"`` at the top level instead of
    ``type: "planning"`` (a reasoning tag) plus ``action.kind: "FALLBACK"``.
    They also occasionally flatten TOOL_CALL / CHECK / FINAL_ANSWER.
    """
    if not isinstance(obj, dict):
        return obj

    out = dict(obj)
    top_type = out.get("type")
    has_action = "action" in out and isinstance(out.get("action"), dict)

    # Flat FALLBACK: { "step", "type": "FALLBACK"|"fallback", "fallback_type", ... }
    if (
        isinstance(top_type, str)
        and top_type.upper() == "FALLBACK"
        and not has_action
        and "fallback_type" in out
    ):
        fb_type = out.get("fallback_type")
        reason_fb = str(out.get("reason_for_fallback", "")).strip()
        ask = out.get("ask")
        flag = out.get("flag")
        substitute = out.get("substitute_part")
        reason = out.get("reason")
        if not reason or not str(reason).strip():
            parts = [reason_fb] if reason_fb else []
            if ask:
                parts.append(f"Clarification needed: {ask}")
            if flag:
                parts.append(f"Flag: {flag}")
            reason = " ".join(parts) if parts else "Emitting a fallback because the normal design path cannot proceed."
        reason = str(reason).strip()
        if len(reason) < 20:
            reason = reason + " Additional context is required before the design can continue."
        out["type"] = "planning"
        out["reason"] = reason
        if fb_type == "ASK_USER" and not (ask and str(ask).strip()):
            ask = "Please provide the missing requirements so the design can continue."
        out["action"] = {
            "kind": "FALLBACK",
            "fallback_type": fb_type,
            "reason_for_fallback": reason_fb or "unspecified",
            **({"ask": ask} if ask is not None else {}),
            **({"flag": flag} if flag is not None else {}),
            **({"substitute_part": substitute} if substitute is not None else {}),
        }
        return out

    # Flat TOOL_CALL: { "tool", "args"? } at top level without "action"
    if (
        not has_action
        and isinstance(out.get("tool"), str)
        and "fallback_type" not in out
        and "design_spec" not in out
        and "claim" not in out
    ):
        tool = out.pop("tool")
        args = out.pop("args", {}) or {}
        expect = out.pop("expect", None) or "See prior reasoning."
        if top_type == "TOOL_CALL":
            out.pop("type", None)
        out.setdefault("type", "planning")
        out["action"] = {"kind": "TOOL_CALL", "tool": tool, "args": args, "expect": expect}
        return out

    # Flat CHECK
    if not has_action and out.get("claim") is not None and out.get("method_a") is not None:
        claim = out.pop("claim")
        method_a = out.pop("method_a")
        method_b = out.pop("method_b")
        tol = out.pop("tolerance_pct", 1.0)
        passed = out.pop("passed", True)
        out.setdefault("type", "check")
        out["action"] = {
            "kind": "CHECK",
            "claim": claim,
            "method_a": method_a,
            "method_b": method_b,
            "tolerance_pct": tol,
            "passed": passed,
        }
        return out

    # Flat FINAL_ANSWER (design_spec at top level)
    if not has_action and "design_spec" in out and isinstance(out["design_spec"], dict):
        spec = out.pop("design_spec")
        out.setdefault("type", "planning")
        out.setdefault(
            "reason",
            out.get("reason") or "Emitting the verified FINAL_ANSWER with the assembled design_spec.",
        )
        out["action"] = {"kind": "FINAL_ANSWER", "design_spec": spec}
        return out

    return out


def parse_turn(raw: str) -> Turn:
    """Parse and validate a single turn from a JSON string."""
    obj = json.loads(raw)
    if isinstance(obj, dict):
        obj = _normalize_turn_dict(obj)
    try:
        return Turn.model_validate(obj)
    except ValidationError as exc:
        raise AgentError(f"invalid turn:\n{exc}\n---\n{raw}") from exc


def _check_two_way(check: Check) -> bool:
    a = check.method_a.value
    b = check.method_b.value
    if a == b == 0:
        return True
    denom = max(abs(a), abs(b), 1e-12)
    drift_pct = 100.0 * abs(a - b) / denom
    return drift_pct <= check.tolerance_pct


def _initial_user_message(goal: str) -> dict[str, str]:
    return {
        "role": "user",
        "content": (
            f"GOAL\n{goal}\n\n"
            f"CONTEXT\n{json.dumps({'goal': goal, 'history': []})}\n\n"
            "Emit step 1 now."
        ),
    }


def _tool_result_message(step: int, tool: str, result: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, str]:
    return {
        "role": "user",
        "content": (
            f"TOOL_RESULT step={step} tool={tool}\n"
            f"{json.dumps(result)}\n\n"
            f"CONTEXT\n{json.dumps({'history': history})}\n\n"
            "Emit the next turn (CHECK or FALLBACK)."
        ),
    }


def _check_required_before_tool_message(
    prior_step: int,
    prior_tool: str,
    proposed_step: int,
    proposed_tool: str,
    history: list[dict[str, Any]],
) -> dict[str, str]:
    """Host reminder when the model skips CHECK and issues another TOOL_CALL."""
    return {
        "role": "user",
        "content": (
            f"TOOL_ORDER_VIOLATION proposed_step={proposed_step} proposed_tool={proposed_tool}\n"
            f"After step {prior_step} you ran numeric tool `{prior_tool}`; the protocol requires "
            "the very next assistant turn to be action.kind CHECK verifying that TOOL_RESULT.\n"
            "You must not emit another TOOL_CALL until that CHECK is accepted.\n\n"
            f"CONTEXT\n{json.dumps({'history': history})}\n\n"
            f"Emit exactly one turn: a CHECK for step {prior_step}'s `{prior_tool}` TOOL_RESULT only."
        ),
    }


def _check_ack_message(step: int, passed: bool, history: list[dict[str, Any]]) -> dict[str, str]:
    return {
        "role": "user",
        "content": (
            f"CHECK_ACK step={step} passed={passed}\n\n"
            f"CONTEXT\n{json.dumps({'history': history})}\n\n"
            "Emit the next turn (continue planning, another TOOL_CALL, or FINAL_ANSWER)."
        ),
    }


def _check_rejection_message(
    step: int,
    check: Check,
    *,
    two_way_ok: bool,
    history: list[dict[str, Any]],
) -> dict[str, str]:
    """Tell the model its CHECK was rejected by the host so it can self-correct."""
    a = check.method_a.value
    b = check.method_b.value
    denom = max(abs(a), abs(b), 1e-12)
    drift_pct = 100.0 * abs(a - b) / denom
    if not two_way_ok:
        hint = (
            "The two recomputation methods must agree within tolerance_pct. "
            "Common mistake: for an LED series resistor, pass V = (Vsupply - Vf_LED) "
            "into ohms_law, not the full supply voltage."
        )
    else:
        hint = (
            "Both methods agree numerically, but you set passed=false. "
            "If the claim is actually satisfied, emit a corrected CHECK with passed=true. "
            "If not, emit a new TOOL_CALL with fixed arguments or a FALLBACK: SKIP_AND_FLAG."
        )

    return {
        "role": "user",
        "content": (
            f"CHECK_REJECTION step={step}\n"
            f"claim={check.claim!r}\n"
            f"method_a: {check.method_a.formula} -> {a} {check.method_a.units}\n"
            f"method_b: {check.method_b.formula} -> {b} {check.method_b.units}\n"
            f"tolerance_pct={check.tolerance_pct}\n"
            f"drift_pct={drift_pct:.4f}\n"
            f"your_passed_flag={check.passed}\n"
            f"host_two_way_agreement={two_way_ok}\n\n"
            f"{hint}\n\n"
            f"CONTEXT\n{json.dumps({'history': history})}\n\n"
            "The preceding TOOL_RESULT is still authoritative. Emit exactly one next turn: "
            "a corrected CHECK, a new TOOL_CALL to re-run the same numeric tool with fixed args, "
            "or a FALLBACK."
        ),
    }


def _ask_user_answer_message(step: int, question: str, answer: str, history: list[dict[str, Any]]) -> dict[str, str]:
    return {
        "role": "user",
        "content": (
            f"ASK_USER_RESPONSE step={step}\n"
            f"question={question}\n"
            f"answer={answer}\n\n"
            f"CONTEXT\n{json.dumps({'history': history})}\n\n"
            "Continue the design with this new user input."
        ),
    }


def _clear_pending_question_file() -> None:
    PREFAB_PUBLIC.mkdir(parents=True, exist_ok=True)
    (PREFAB_PUBLIC / "pending_question.json").write_text(
        json.dumps({"pending": False}),
        encoding="utf-8",
    )


def wait_for_frontend_answer(step: int, ask: str, reason_fb: str, timeout_s: float = 900.0) -> str:
    """Block until the React UI submits an answer via ``/api/ask-response``."""
    PREFAB_PUBLIC.mkdir(parents=True, exist_ok=True)
    pending_path = PREFAB_PUBLIC / "pending_question.json"
    response_path = PREFAB_PUBLIC / "user_response.json"
    if response_path.exists():
        try:
            response_path.unlink()
        except OSError:
            pass
    qid = str(uuid.uuid4())
    pending_path.write_text(
        json.dumps(
            {
                "pending": True,
                "id": qid,
                "step": step,
                "ask": ask,
                "reason_for_fallback": reason_fb,
                "ts": time.time(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"\n[agent] ASK_USER — answer in the prefab **Guided flow** panel "
        f"(question id {qid[:8]}…). Waiting up to {int(timeout_s)}s…"
    )
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if response_path.exists():
            try:
                data = json.loads(response_path.read_text(encoding="utf-8"))
                if data.get("id") == qid and isinstance(data.get("answer"), str):
                    ans = str(data["answer"]).strip()
                    try:
                        response_path.unlink()
                    except OSError:
                        pass
                    pending_path.write_text(json.dumps({"pending": False}), encoding="utf-8")
                    return ans
            except (json.JSONDecodeError, OSError):
                pass
        time.sleep(0.3)
    pending_path.write_text(json.dumps({"pending": False}), encoding="utf-8")
    return ""


# ---------------------------------------------------------------------------
# LLM backends
# ---------------------------------------------------------------------------


class LlmBackend:
    name: str = "abstract"

    def reply(self, messages: list[dict[str, str]]) -> str:
        raise NotImplementedError


class OpenAIBackend(LlmBackend):
    name = "openai"

    def __init__(self, model: str = "gpt-4o-mini") -> None:
        from openai import OpenAI

        self._client = OpenAI()
        self._model = model

    def reply(self, messages: list[dict[str, str]]) -> str:
        resp = self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            temperature=0.0,
            response_format={"type": "json_object"},
        )
        return resp.choices[0].message.content or ""


class ReplayBackend(LlmBackend):
    """Replay a JSONL file of pre-recorded turns.

    Each line is a valid ``Turn`` JSON object. The backend yields one per
    ``reply`` call, ignoring the supplied messages.
    """

    name = "replay"

    def __init__(self, path: Path) -> None:
        self._iter: Iterable[str] = iter(self._read(path))

    @staticmethod
    def _read(path: Path) -> list[str]:
        lines: list[str] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                lines.append(line)
        return lines

    def reply(self, messages: list[dict[str, str]]) -> str:
        try:
            return next(iter(self._iter))
        except StopIteration as exc:
            raise AgentError("replay transcript exhausted before FINAL_ANSWER.") from exc


def make_backend(args: argparse.Namespace) -> LlmBackend:
    if args.replay:
        return ReplayBackend(Path(args.replay))
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. Either export it or pass "
            "--replay examples/moisture_sensor_transcript.jsonl"
        )
    return OpenAIBackend(model=args.model)


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------


def run(goal: str, backend: LlmBackend, *, interactive_ask: bool = True, frontend_ask: bool = False) -> dict[str, Any]:
    system_prompt = load_system_prompt()
    messages: list[dict[str, str]] = [
        {"role": "system", "content": system_prompt},
        _initial_user_message(goal),
    ]

    _clear_pending_question_file()
    push_to_prefab(design_spec=empty_envelope(goal), log_turn=None)
    Path(__file__).resolve().parent.parent.joinpath("prefab", "public", "log.jsonl").write_text("", encoding="utf-8")

    history: list[dict[str, Any]] = []
    pending_numeric_check: tuple[int, str] | None = None
    check_rejections = 0

    for turn_index in range(1, MAX_TURNS + 1):
        raw = backend.reply(messages)
        turn = parse_turn(raw)
        _print_turn(turn)

        if pending_numeric_check is not None and isinstance(turn.action, ToolCall):
            prior_step, prior_tool = pending_numeric_check
            print(
                f"  !! Host: CHECK required for step {prior_step} ({prior_tool}) "
                f"before a new TOOL_CALL (you proposed {turn.action.tool} at step {turn.step})."
            )
            messages.append(
                _check_required_before_tool_message(
                    prior_step,
                    prior_tool,
                    turn.step,
                    turn.action.tool,
                    history,
                )
            )
            continue

        push_to_prefab(design_spec=None, log_turn=turn.model_dump(by_alias=True))
        history.append({"step": turn.step, "type": turn.type, "kind": turn.action.kind})

        messages.append({"role": "assistant", "content": raw})

        if isinstance(turn.action, ToolCall):
            result = call_tool(turn.action.tool, turn.action.args)
            print(f"  -> tool_result: {json.dumps(result)}")
            if turn.action.tool in NUMERIC_TOOLS:
                pending_numeric_check = (turn.step, turn.action.tool)
            messages.append(_tool_result_message(turn.step, turn.action.tool, result, history))
            continue

        if isinstance(turn.action, Check):
            if pending_numeric_check is None:
                raise AgentError(f"step {turn.step}: CHECK without a preceding numeric TOOL_CALL.")
            two_ok = _check_two_way(turn.action)
            if not two_ok or not turn.action.passed:
                check_rejections += 1
                if check_rejections > MAX_CHECK_REJECTIONS:
                    raise AgentError(
                        f"step {turn.step}: exceeded {MAX_CHECK_REJECTIONS} CHECK rejections; "
                        "the model is stuck in a self-check loop."
                    )
                if not two_ok:
                    print(
                        "  !! CHECK rejected: the two methods disagree beyond tolerance "
                        f"(your passed={turn.action.passed}). Asking the model to correct."
                    )
                else:
                    print(
                        "  !! CHECK rejected: methods agree numerically but passed=false. "
                        "Asking the model to correct or fall back."
                    )
                messages.append(
                    _check_rejection_message(turn.step, turn.action, two_way_ok=two_ok, history=history)
                )
                continue
            check_rejections = 0
            pending_numeric_check = None
            messages.append(_check_ack_message(turn.step, turn.action.passed, history))
            continue

        if isinstance(turn.action, FinalAnswer):
            spec = normalize_design_spec(turn.action.design_spec.model_dump())
            push_to_prefab(design_spec=spec | {"status": "done"}, log_turn=None)
            print("\nFINAL_ANSWER recorded; wrote prefab/public/design.json (status=done).")
            print(
                "  Dashboard: if Vite is running, open http://127.0.0.1:5173/ — the same page "
                "updates within ~1s. Scroll past **Guided flow** for BOM, schematic, power, and battery."
            )
            return {"status": "done", "design_spec": spec, "turns": turn_index}

        if isinstance(turn.action, Fallback):
            if turn.action.fallback_type == "ASK_USER" and interactive_ask and turn.action.ask:
                pending_numeric_check = None
                envelope = empty_envelope(goal) | {
                    "status": "in_progress",
                    "fallback": turn.action.model_dump(),
                }
                push_to_prefab(design_spec=envelope, log_turn=None)
                if frontend_ask:
                    user_answer = wait_for_frontend_answer(
                        turn.step,
                        turn.action.ask,
                        turn.action.reason_for_fallback,
                    )
                else:
                    print("\nASK_USER requested. Provide an answer to continue (blank to stop):")
                    print(f"Q: {turn.action.ask}")
                    try:
                        user_answer = input("> ").strip()
                    except EOFError:
                        user_answer = ""
                if not user_answer:
                    print("\nNo user input provided. Stopping at fallback.")
                    return {"status": "fallback", "fallback": turn.action.model_dump(), "turns": turn_index}
                messages.append(
                    _ask_user_answer_message(turn.step, turn.action.ask, user_answer, history)
                )
                continue
            envelope = empty_envelope(goal) | {
                "status": "fallback",
                "fallback": turn.action.model_dump(),
            }
            push_to_prefab(design_spec=envelope, log_turn=None)
            print("\nFALLBACK; surfaced to the prefab UI. Stopping.")
            return {"status": "fallback", "fallback": turn.action.model_dump(), "turns": turn_index}

    raise AgentError(f"agent exceeded MAX_TURNS={MAX_TURNS} without terminating.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the DIY Electronics Designer agent.")
    parser.add_argument("--goal", required=True, help="Plain-English DIY goal.")
    parser.add_argument(
        "--replay",
        default=None,
        help="Replay a JSONL transcript instead of calling an LLM.",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
        help="OpenAI model for live runs (overrides $OPENAI_MODEL).",
    )
    parser.add_argument(
        "--no-interactive-ask",
        action="store_true",
        help="Disable stdin handling for ASK_USER fallbacks (legacy stop-on-fallback behavior).",
    )
    parser.add_argument(
        "--frontend-ask",
        action="store_true",
        help="For ASK_USER, show the question in the prefab UI and accept answers via the local ask API.",
    )
    parser.add_argument(
        "--external-ask-server",
        action="store_true",
        help="Do not bind the ask HTTP port in this process; use the parent prefab server (run.py).",
    )
    args = parser.parse_args(argv)

    if args.external_ask_server and not args.frontend_ask:
        parser.error("--external-ask-server requires --frontend-ask")

    if args.frontend_ask:
        if args.external_ask_server:
            port = int(os.environ.get("ASK_API_PORT", "8765"))
            write_ask_api_port_file(port)
            print(
                f"[agent] using external prefab API at http://127.0.0.1:{port} "
                f"(POST /api/ask-response — started by run.py)"
            )
        else:
            port = start_ask_server_background()
            write_ask_api_port_file(port)
            print(f"[agent] ask API: http://127.0.0.1:{port}  (POST /api/ask-response)")
    else:
        write_ask_api_port_file(None)

    backend = make_backend(args)
    print(f"[agent] backend={backend.name}  goal={args.goal!r}")
    result = run(
        args.goal,
        backend,
        interactive_ask=not args.no_interactive_ask,
        frontend_ask=args.frontend_ask,
    )
    print(f"\n[agent] terminated status={result['status']} turns={result['turns']}")
    return 0 if result["status"] in {"done", "fallback"} else 1


if __name__ == "__main__":
    sys.exit(main())
