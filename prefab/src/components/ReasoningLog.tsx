import type { LogTurn } from "../lib/types";

type Props = { log: LogTurn[] };

const typeColor: Record<string, string> = {
  planning: "text-sky-300 border-sky-700",
  physics: "text-fuchsia-300 border-fuchsia-700",
  arithmetic: "text-amber-300 border-amber-700",
  selection: "text-violet-300 border-violet-700",
  lookup: "text-cyan-300 border-cyan-700",
  logic: "text-emerald-300 border-emerald-700",
  check: "text-lime-300 border-lime-700",
};

const kindBadge: Record<string, string> = {
  TOOL_CALL: "bg-sky-700/40 text-sky-200",
  CHECK: "bg-lime-700/40 text-lime-200",
  FINAL_ANSWER: "bg-emerald-700/40 text-emerald-200",
  FALLBACK: "bg-amber-700/40 text-amber-200",
};

export default function ReasoningLog({ log }: Props) {
  if (log.length === 0) {
    return <div className="text-slate-500 italic text-sm">No turns yet.</div>;
  }
  const recent = log.slice(-20);
  return (
    <ol className="space-y-2 font-mono text-sm max-h-[420px] overflow-y-auto pr-2">
      {recent.map((t) => (
        <li
          key={t.step}
          className={`border-l-2 pl-3 py-1.5 ${typeColor[t.type] ?? "text-slate-300 border-slate-700"}`}
        >
          <div className="flex items-center gap-2 mb-1">
            <span className="text-slate-500">#{t.step}</span>
            <span className="uppercase tracking-wider text-[10px] opacity-80">{t.type}</span>
            <span
              className={`px-1.5 py-[1px] rounded text-[10px] uppercase tracking-wider ${
                kindBadge[t.action.kind] ?? "bg-slate-700 text-slate-200"
              }`}
            >
              {t.action.kind}
            </span>
          </div>
          <div className="text-slate-300 whitespace-pre-wrap leading-snug">{t.reason}</div>
        </li>
      ))}
    </ol>
  );
}
