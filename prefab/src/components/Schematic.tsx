import type { SchematicEdge, SchematicNode } from "../lib/types";

type Props = {
  schematic: { nodes: SchematicNode[]; edges: SchematicEdge[] };
};

const kindColors: Record<string, string> = {
  rail: "#a3e635",
  mcu: "#60a5fa",
  sensor: "#f472b6",
  resistor: "#fbbf24",
  led: "#fb7185",
  buzzer: "#f87171",
  capacitor: "#a78bfa",
  transistor: "#22d3ee",
  battery: "#34d399",
};

function nodeKey(addr: string): string {
  return addr.split(".")[0];
}

export default function Schematic({ schematic }: Props) {
  const { nodes, edges } = schematic;
  if (nodes.length === 0) {
    return <div className="text-slate-500 italic text-sm">Schematic not yet generated.</div>;
  }

  const width = 520;
  const height = Math.max(220, nodes.length * 60 + 40);
  const x = width / 2;

  const positions = new Map<string, { x: number; y: number }>();
  nodes.forEach((n, i) => {
    positions.set(n.id, { x, y: 40 + i * ((height - 80) / Math.max(1, nodes.length - 1)) });
  });

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full h-full">
      {edges.map((e, i) => {
        const a = positions.get(nodeKey(e.from));
        const b = positions.get(nodeKey(e.to));
        if (!a || !b) return null;
        const midX = (a.x + b.x) / 2 + 80;
        const midY = (a.y + b.y) / 2;
        return (
          <g key={i}>
            <path
              d={`M ${a.x + 60} ${a.y} C ${midX} ${a.y}, ${midX} ${b.y}, ${b.x + 60} ${b.y}`}
              stroke="#475569"
              strokeWidth={1.5}
              fill="none"
              strokeDasharray={e.label?.includes("V drop") ? "4 4" : ""}
            />
            {e.label && (
              <text
                x={midX + 4}
                y={midY - 4}
                fill="#94a3b8"
                fontSize={11}
                fontFamily="ui-monospace, monospace"
              >
                {e.label}
              </text>
            )}
          </g>
        );
      })}
      {nodes.map((n) => {
        const p = positions.get(n.id)!;
        const color = kindColors[n.kind] ?? "#94a3b8";
        return (
          <g key={n.id} transform={`translate(${p.x - 60}, ${p.y - 18})`}>
            <rect width={120} height={36} rx={6} fill="#0f172a" stroke={color} strokeWidth={1.5} />
            <text x={60} y={15} textAnchor="middle" fill={color} fontSize={11} fontFamily="ui-monospace, monospace">
              {n.kind.toUpperCase()}
            </text>
            <text x={60} y={30} textAnchor="middle" fill="#e2e8f0" fontSize={12}>
              {n.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
