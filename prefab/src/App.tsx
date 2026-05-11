import { useEffect, useState } from "react";
import type { DesignSpec, LogTurn } from "./lib/types";
import BomTable from "./components/BomTable";
import Schematic from "./components/Schematic";
import PowerBar from "./components/PowerBar";
import BatteryGauge from "./components/BatteryGauge";
import ReasoningLog from "./components/ReasoningLog";
import GuidedFlow from "./components/GuidedFlow";
import ProjectLauncher from "./components/ProjectLauncher";

const POLL_MS = 1000;

function statusBadge(status: DesignSpec["status"]) {
  if (status === "done") return "bg-emerald-700/40 text-emerald-300 border-emerald-600";
  if (status === "fallback") return "bg-amber-700/40 text-amber-300 border-amber-600";
  return "bg-sky-700/40 text-sky-300 border-sky-600";
}

function isPlaceholderGoal(goal: string) {
  return goal.includes("Choose a project") || goal.includes("Start design run");
}

export default function App() {
  const [design, setDesign] = useState<DesignSpec | null>(null);
  const [updatedAt, setUpdatedAt] = useState<number>(0);
  const [log, setLog] = useState<LogTurn[]>([]);
  const [apiFull, setApiFull] = useState(false);
  const [sessionRunning, setSessionRunning] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function tick() {
      try {
        const ex = await fetch(`/api/examples?t=${Date.now()}`, { cache: "no-store" });
        if (!cancelled) setApiFull(ex.ok);

        const sess = await fetch(`/api/session?t=${Date.now()}`, { cache: "no-store" });
        if (!cancelled && sess.ok) {
          const j = (await sess.json()) as { running?: boolean };
          setSessionRunning(!!j.running);
        }

        const d = await fetch(`design.json?t=${Date.now()}`, { cache: "no-store" });
        if (d.ok) {
          const env = await d.json();
          const spec: DesignSpec = env.design_spec ?? env;
          if (!cancelled) {
            setDesign(spec);
            setUpdatedAt(env.updated_at ?? Date.now() / 1000);
          }
        }
        const l = await fetch(`log.jsonl?t=${Date.now()}`, { cache: "no-store" });
        if (l.ok) {
          const text = await l.text();
          const turns: LogTurn[] = text
            .split("\n")
            .map((s) => s.trim())
            .filter(Boolean)
            .map((s) => {
              try {
                return JSON.parse(s) as LogTurn;
              } catch {
                return null;
              }
            })
            .filter((x): x is LogTurn => x !== null);
          if (!cancelled) setLog(turns);
        }
      } catch {
        // file may not exist yet; the next tick will retry.
      }
    }
    tick();
    const id = window.setInterval(tick, POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, []);

  if (!design) {
    return (
      <div className="min-h-screen flex items-center justify-center text-slate-400 font-mono">
        Waiting for <code className="mx-2 px-2 py-1 bg-slate-800 rounded">design.json</code> from the agent…
      </div>
    );
  }

  const launcherVisible =
    apiFull &&
    !sessionRunning &&
    (isPlaceholderGoal(design.goal) || design.status === "done" || design.status === "fallback");

  return (
    <div className="min-h-screen p-6 max-w-[1400px] mx-auto">
      <header className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">DIY Electronics Designer</h1>
          <p className="text-slate-400 text-sm font-mono mt-1 max-w-3xl">{design.goal}</p>
        </div>
        <div className="flex items-center gap-3">
          <span
            className={`px-3 py-1 text-xs font-mono uppercase tracking-wider border rounded ${statusBadge(
              design.status,
            )}`}
          >
            {design.status ?? "ready"}
          </span>
          <span className="text-xs text-slate-500 font-mono">
            updated {updatedAt ? new Date(updatedAt * 1000).toLocaleTimeString() : "—"}
          </span>
        </div>
      </header>

      <ProjectLauncher visible={launcherVisible} />

      <GuidedFlow log={log} designStatus={design.status} />

      {design.status === "done" && (
        <div
          className="mb-6 rounded-lg border border-emerald-600/60 bg-emerald-950/35 px-4 py-3 text-sm"
          role="status"
        >
          <p className="text-emerald-200 font-medium">Design complete — this is the final view</p>
          <p className="text-slate-300 mt-1">
            There is no separate URL. The badge above shows <code className="text-emerald-300/90">done</code>.
            Scroll down for the <strong>Bill of Materials</strong>, <strong>Schematic</strong>,{" "}
            <strong>Power budget</strong>, and <strong>Battery</strong> panels (they refresh automatically
            about every second while this tab is open).
          </p>
          <a
            href="#design-results"
            className="inline-block mt-2 text-emerald-400/90 underline underline-offset-2 hover:text-emerald-300"
          >
            Jump to BOM &amp; schematic
          </a>
        </div>
      )}

      {design.status === "fallback" && design.fallback && (
        <div className="mb-6 border border-amber-600 bg-amber-900/30 rounded-lg p-4">
          <div className="text-amber-300 font-mono text-sm uppercase tracking-wider mb-1">
            Fallback: {design.fallback.fallback_type}
          </div>
          <div className="text-slate-200">{design.fallback.reason_for_fallback}</div>
          {design.fallback.ask && (
            <div className="mt-2 text-slate-300 italic">{design.fallback.ask}</div>
          )}
        </div>
      )}

      <p className="text-slate-300 mb-6 max-w-4xl">{design.summary}</p>

      <div id="design-results" className="grid scroll-mt-24 grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="bg-slate-900/60 border border-slate-800 rounded-lg p-4">
          <h2 className="text-lg font-medium mb-3">Bill of Materials</h2>
          <BomTable bom={design.bom} currency={design.currency} total={design.cost_total} />
        </section>

        <section className="bg-slate-900/60 border border-slate-800 rounded-lg p-4">
          <h2 className="text-lg font-medium mb-3">Schematic</h2>
          <Schematic schematic={design.schematic} />
        </section>

        <section className="bg-slate-900/60 border border-slate-800 rounded-lg p-4">
          <h2 className="text-lg font-medium mb-3">Power Budget</h2>
          <PowerBar power={design.power} />
        </section>

        <section className="bg-slate-900/60 border border-slate-800 rounded-lg p-4">
          <h2 className="text-lg font-medium mb-3">Battery Life</h2>
          <BatteryGauge battery={design.battery} />
        </section>

        <section className="bg-slate-900/60 border border-slate-800 rounded-lg p-4 lg:col-span-2">
          <h2 className="text-lg font-medium mb-3">Reasoning Log</h2>
          <ReasoningLog log={log} />
        </section>
      </div>
    </div>
  );
}
