export type BomLine = {
  ref: string;
  part_id: string;
  qty: number;
  unit_price: number;
  currency: string;
};

export type SchematicNode = {
  id: string;
  kind: string;
  label: string;
};

export type SchematicEdge = {
  from: string;
  to: string;
  label?: string;
};

export type PowerBranch = {
  name: string;
  V: number;
  I_mA: number;
  duty: number;
};

export type Battery = {
  chemistry: string;
  capacity_mAh: number;
  derating: number;
  life_hours: number;
  life_days: number;
};

export type DesignSpec = {
  goal: string;
  summary: string;
  bom: BomLine[];
  schematic: { nodes: SchematicNode[]; edges: SchematicEdge[] };
  power: { branches: PowerBranch[]; avg_mA: number; peak_mA: number };
  battery: Battery | null;
  cost_total: number;
  currency: string;
  status?: "in_progress" | "done" | "fallback";
  fallback?: {
    fallback_type: string;
    reason_for_fallback: string;
    ask?: string | null;
    flag?: string | null;
  };
};

export type DesignEnvelope = {
  updated_at: number;
  design_spec: DesignSpec;
};

export type LogTurn = {
  step: number;
  type: string;
  reason: string;
  action: { kind: string } & Record<string, unknown>;
};

export type PendingQuestion = {
  pending: boolean;
  id?: string;
  step?: number;
  ask?: string;
  reason_for_fallback?: string;
  ts?: number;
};

export type AskApiPort = {
  port: number | null;
};
