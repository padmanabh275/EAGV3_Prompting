import type { Battery } from "../lib/types";

type Props = { battery: Battery | null };

export default function BatteryGauge({ battery }: Props) {
  if (!battery) {
    return <div className="text-slate-500 italic text-sm">No battery in this design.</div>;
  }
  const days = battery.life_days;
  const pct = Math.max(2, Math.min(100, (days / 365) * 100));
  const tone =
    days >= 30 ? "bg-emerald-500" : days >= 7 ? "bg-amber-500" : "bg-rose-500";
  return (
    <div className="space-y-3 font-mono">
      <div className="text-sm text-slate-400">{battery.chemistry} — {battery.capacity_mAh} mAh (derate {battery.derating})</div>
      <div className="w-full bg-slate-800 rounded h-4 overflow-hidden">
        <div className={`${tone} h-4 rounded`} style={{ width: `${pct}%` }} />
      </div>
      <div className="grid grid-cols-2 gap-4 text-sm">
        <div className="bg-slate-800/60 rounded p-3">
          <div className="text-slate-400 text-xs uppercase tracking-wider">Hours</div>
          <div className="text-xl text-emerald-400">{battery.life_hours.toFixed(1)}</div>
        </div>
        <div className="bg-slate-800/60 rounded p-3">
          <div className="text-slate-400 text-xs uppercase tracking-wider">Days</div>
          <div className="text-xl text-emerald-400">{battery.life_days.toFixed(1)}</div>
        </div>
      </div>
    </div>
  );
}
