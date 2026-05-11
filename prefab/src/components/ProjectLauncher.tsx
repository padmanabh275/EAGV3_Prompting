import { useCallback, useEffect, useState } from "react";

type Example = { title: string; goal: string };

type Props = {
  /** Parent ``run.py`` serves /api/examples and /api/start-design (prefab local API). */
  visible: boolean;
  onStarted?: () => void;
};

export default function ProjectLauncher({ visible, onStarted }: Props) {
  const [examples, setExamples] = useState<Example[]>([]);
  const [goal, setGoal] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!visible) return;
    let cancelled = false;
    fetch(`/api/examples?t=${Date.now()}`, { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => {
        if (cancelled || !j?.examples) return;
        setExamples(j.examples as Example[]);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [visible]);

  const start = useCallback(async () => {
    setErr(null);
    const g = goal.trim();
    if (g.length < 12) {
      setErr("Please enter a bit more detail (at least a full sentence).");
      return;
    }
    setBusy(true);
    try {
      const res = await fetch("/api/start-design", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ goal: g }),
      });
      const txt = await res.text();
      let msg = txt;
      try {
        const j = JSON.parse(txt) as { ok?: boolean; error?: string };
        if (j.error) msg = j.error;
      } catch {
        /* raw */
      }
      if (!res.ok) {
        setErr(msg || `HTTP ${res.status}`);
        return;
      }
      onStarted?.();
    } catch (e) {
      setErr(String(e));
    } finally {
      setBusy(false);
    }
  }, [goal, onStarted]);

  if (!visible) return null;

  return (
    <section className="mb-6 rounded-xl border border-slate-700 bg-gradient-to-br from-slate-900/90 to-slate-950/90 p-5 shadow-lg">
      <h2 className="text-lg font-semibold text-white mb-1">What do you want to build?</h2>
      <p className="text-slate-400 text-sm mb-4 max-w-3xl">
        Describe an electronics project in plain English. The agent will propose a BOM, schematic, power budget,
        and cost. Pick an example below or write your own, then start the run.
      </p>

      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-2 mb-4">
        {examples.map((ex) => (
          <button
            key={ex.title}
            type="button"
            onClick={() => {
              setGoal(ex.goal);
              setErr(null);
            }}
            className="text-left text-sm rounded-lg border border-slate-700 bg-slate-800/50 px-3 py-2 text-slate-200 hover:border-sky-600 hover:bg-slate-800 transition-colors"
          >
            <span className="font-medium text-sky-300">{ex.title}</span>
            <span className="block text-slate-500 text-xs mt-1 line-clamp-2">{ex.goal}</span>
          </button>
        ))}
      </div>

      <label className="block text-xs font-mono uppercase tracking-wider text-slate-500 mb-1">Your goal</label>
      <textarea
        value={goal}
        onChange={(e) => setGoal(e.target.value)}
        rows={4}
        className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-slate-100 text-sm font-sans focus:outline-none focus:ring-2 focus:ring-sky-600/50 mb-3"
        placeholder="e.g. Battery-powered soil moisture sensor with buzzer when dry, 3.3V MCU, INR 1200 budget…"
      />

      {err && (
        <div className="mb-3 rounded border border-red-900/60 bg-red-950/40 px-3 py-2 text-sm text-red-200">{err}</div>
      )}

      <button
        type="button"
        disabled={busy}
        onClick={() => void start()}
        className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-medium text-white hover:bg-sky-500 disabled:opacity-50"
      >
        {busy ? "Starting…" : "Start design run"}
      </button>
      <p className="text-slate-500 text-xs mt-2">
        Requires <code className="text-slate-400">OPENAI_API_KEY</code> in <code className="text-slate-400">.env</code>{" "}
        (live LLM). For offline replay, use <code className="text-slate-400">python run.py</code> without{" "}
        <code className="text-slate-400">--from-ui</code>.
      </p>
    </section>
  );
}
