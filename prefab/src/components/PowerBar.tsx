import type { PowerBranch } from "../lib/types";

type Props = {
  power: { branches: PowerBranch[]; avg_mA: number; peak_mA: number };
};

export default function PowerBar({ power }: Props) {
  if (power.branches.length === 0) {
    return <div className="text-slate-500 italic text-sm">Power budget not yet computed.</div>;
  }
  const max = Math.max(...power.branches.map((b) => b.I_mA), 0.001);
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-4 text-sm font-mono">
        <div className="bg-slate-800/60 rounded p-3">
          <div className="text-slate-400 text-xs uppercase tracking-wider">Avg current</div>
          <div className="text-emerald-400 text-xl">{power.avg_mA.toFixed(3)} mA</div>
        </div>
        <div className="bg-slate-800/60 rounded p-3">
          <div className="text-slate-400 text-xs uppercase tracking-wider">Peak current</div>
          <div className="text-amber-400 text-xl">{power.peak_mA.toFixed(2)} mA</div>
        </div>
      </div>
      <div className="space-y-2">
        {power.branches.map((b) => {
          const w = (b.I_mA / max) * 100;
          const dutyW = (b.duty * 100).toFixed(1);
          return (
            <div key={b.name}>
              <div className="flex justify-between text-xs font-mono text-slate-400 mb-1">
                <span>{b.name}</span>
                <span>
                  {b.I_mA} mA @ duty {dutyW}%
                </span>
              </div>
              <div className="w-full bg-slate-800 rounded h-2 relative">
                <div
                  className="bg-sky-500 h-2 rounded"
                  style={{ width: `${w}%` }}
                />
                <div
                  className="bg-sky-300/70 h-2 rounded absolute top-0 left-0"
                  style={{ width: `${w * b.duty}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
