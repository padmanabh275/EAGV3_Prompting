"""Pydantic models for the agent's JSON turn protocol and the final DesignSpec.

Every turn the agent emits is validated against ``Turn``. The four action
variants (``TOOL_CALL``, ``CHECK``, ``FINAL_ANSWER``, ``FALLBACK``) are
discriminated by ``action.kind``.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field, field_validator, model_validator


ReasoningType = Literal[
    "planning",
    "physics",
    "arithmetic",
    "selection",
    "lookup",
    "logic",
    "check",
]


ToolName = Literal[
    "ohms_law",
    "power_budget",
    "battery_life",
    "component_db",
    "price_lookup",
    "design_crud",
]


FallbackType = Literal[
    "ASK_USER",
    "SUBSTITUTE",
    "USE_CACHED",
    "SKIP_AND_FLAG",
]


class ToolCall(BaseModel):
    kind: Literal["TOOL_CALL"]
    tool: ToolName
    args: dict[str, Any] = Field(default_factory=dict)
    expect: str = Field(..., min_length=1)


class CheckMethod(BaseModel):
    formula: str = Field(..., min_length=1)
    value: float
    units: str = Field(..., min_length=1)


class Check(BaseModel):
    kind: Literal["CHECK"]
    claim: str = Field(..., min_length=1)
    method_a: CheckMethod
    method_b: CheckMethod
    tolerance_pct: float = Field(..., gt=0, le=100)
    passed: bool


class BomLine(BaseModel):
    ref: str = Field(..., min_length=1)
    part_id: str = Field(..., min_length=1)
    qty: int = Field(..., gt=0)
    unit_price: float = Field(..., ge=0)
    currency: str = Field(default="INR", min_length=1)


class SchematicNode(BaseModel):
    id: str = Field(..., min_length=1)
    kind: str = Field(..., min_length=1)
    label: str = Field(..., min_length=1)


class SchematicEdge(BaseModel):
    from_: str = Field(..., alias="from", min_length=1)
    to: str = Field(..., min_length=1)
    label: str = Field(default="", description="Optional edge label (e.g. voltage drop).")

    model_config = {"populate_by_name": True}


class Schematic(BaseModel):
    nodes: list[SchematicNode]
    edges: list[SchematicEdge]


class PowerBranch(BaseModel):
    name: str = Field(..., min_length=1)
    V: float = Field(..., gt=0)
    I_mA: float = Field(..., ge=0)
    duty: float = Field(..., ge=0, le=1)


class PowerBudget(BaseModel):
    branches: list[PowerBranch]
    avg_mA: float = Field(..., ge=0)
    peak_mA: float = Field(..., ge=0)


class Battery(BaseModel):
    chemistry: str
    capacity_mAh: float = Field(..., gt=0)
    derating: float = Field(default=0.8, gt=0, le=1)
    life_hours: float = Field(..., ge=0)
    life_days: float = Field(..., ge=0)


class DesignSpec(BaseModel):
    goal: str = Field(..., min_length=1)
    summary: str = Field(..., min_length=1)
    bom: list[BomLine]
    schematic: Schematic
    power: PowerBudget
    battery: Battery | None = None
    cost_total: float = Field(..., ge=0)
    currency: str = Field(default="INR", min_length=1)


class FinalAnswer(BaseModel):
    kind: Literal["FINAL_ANSWER"]
    design_spec: DesignSpec


class Fallback(BaseModel):
    kind: Literal["FALLBACK"]
    fallback_type: FallbackType
    reason_for_fallback: str = Field(..., min_length=1)
    ask: str | None = None
    substitute_part: dict[str, Any] | None = None
    flag: str | None = None

    @model_validator(mode="after")
    def _validate_fallback_payload(self) -> "Fallback":
        if self.fallback_type == "ASK_USER" and not (self.ask and self.ask.strip()):
            raise ValueError("ASK_USER fallback requires non-empty `ask` text.")
        if self.fallback_type == "SUBSTITUTE" and not self.substitute_part:
            raise ValueError("SUBSTITUTE fallback requires `substitute_part`.")
        if self.fallback_type == "SKIP_AND_FLAG" and not (self.flag and self.flag.strip()):
            raise ValueError("SKIP_AND_FLAG fallback requires non-empty `flag`.")
        return self


Action = Annotated[
    Union[ToolCall, Check, FinalAnswer, Fallback],
    Field(discriminator="kind"),
]


class Turn(BaseModel):
    step: int = Field(..., ge=1)
    type: ReasoningType
    reason: str = Field(..., min_length=20, description="Step-by-step prose; no numeric computation.")
    action: Action

    @field_validator("reason")
    @classmethod
    def _reason_is_prose(cls, v: str) -> str:
        if "```" in v:
            raise ValueError("reason must be plain prose, no code fences.")
        return v


__all__ = [
    "ReasoningType",
    "ToolName",
    "FallbackType",
    "ToolCall",
    "CheckMethod",
    "Check",
    "BomLine",
    "SchematicNode",
    "SchematicEdge",
    "Schematic",
    "PowerBranch",
    "PowerBudget",
    "Battery",
    "DesignSpec",
    "FinalAnswer",
    "Fallback",
    "Turn",
]
