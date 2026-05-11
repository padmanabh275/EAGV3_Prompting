import { useEffect, useState } from "react";
import type { AskApiPort, DesignSpec, LogTurn, PendingQuestion } from "../lib/types";

const POLL_MS = 1000;

function stepTitle(t: LogTurn): string {
  const k = t.action.kind;
  if (k === "TOOL_CALL") {
    const tool = (t.action as { tool?: string }).tool ?? "?";
    return `Step ${t.step}: run tool “${tool}”`;
  }
  if (k === "CHECK") return `Step ${t.step}: self-check (two-way verify)`;
  if (k === "FINAL_ANSWER") return `Step ${t.step}: final BOM + schematic`;
  if (k === "FALLBACK") {
    const ft = (t.action as { fallback_type?: string }).fallback_type ?? "fallback";
    return `Step ${t.step}: ${ft.replace(/_/g, " ")}`;
  }
  return `Step ${t.step}: ${k}`;
}

type Props = {
  log: LogTurn[];
  designStatus?: DesignSpec["status"];
};

export default function GuidedFlow({ log, designStatus }: Props) {
  const [pending, setPending] = useState<PendingQuestion | null>(null);
  const [answer, setAnswer] = useState("");
  const [submitErr, setSubmitErr] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [apiPort, setApiPort] = useState<number | null | "unknown">("unknown");

  useEffect(() => {
    let cancelled = false;
    async function poll() {
      try {
        const r = await fetch(`ask_api_port.json?t=${Date.now()}`, { cache: "no-store" });
        if (r.ok) {
          const j = (await r.json()) as AskApiPort;
          if (!cancelled) {
            if (typeof j.port === "number") setApiPort(j.port);
            else if (j.port === null) setApiPort(null);
          }
        }
        const pq = await fetch(`pending_question.json?t=${Date.now()}`, { cache: "no-store" });
        if (pq.ok) {
          const q = (await pq.json()) as PendingQuestion;
          if (!cancelled) {
            if (q.pending && q.id && q.ask) setPending(q);
            else setPending(null);
          }
        }
      } catch {
        // ignore transient fetch errors
      }
    }
    poll();
    const id = window.setInterval(poll, POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, []);

  async function submit() {
    if (!pending?.id) return;
    setSubmitErr(null);
    setSubmitting(true);
    try {
      const res = await fetch("/api/ask-response", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: pending.id, answer }),
      });
      if (!res.ok) {
        const txt = await res.text();
        setSubmitErr(txt || `HTTP ${res.status}`);
      } else {
        setAnswer("");
      }
    } catch (e) {
      setSubmitErr(String(e));
    } finally {
      setSubmitting(false);
    }
  }

  const steps = log.slice(-40);

  return (
    <section className="bg-slate-900/80 border border-slate-700 rounded-lg p-5 lg:col-span-2">
      <h2 className="text-lg font-semibold mb-1">Guided flow</h2>
      <p className="text-slate-400 text-sm mb-4">
        Plain-language view of each agent turn. When the model asks a question, use the yellow box — the run
        continues as soon as you submit. Dashboard status:{" "}
        <span className="text-slate-200 font-mono">{designStatus ?? "—"}</span>
        {apiPort !== "unknown" && apiPort !== null && (
          <span className="text-slate-500 font-mono text-xs ml-2">· ask API 127.0.0.1:{apiPort}</span>
        )}
      </p>

      {apiPort === null && (
        <p className="text-xs text-slate-500 mb-3">
          In-browser answers are available when you start the agent with <code className="text-slate-300">python run.py</code>{" "}
          (not <code className="text-slate-300">--no-ui</code>) so the small ask API is running.
        </p>
      )}

      {pending?.pending && pending.ask && (
        <div className="mb-5 rounded-lg border border-amber-500/60 bg-amber-950/40 p-4">
          <div className="text-amber-200 text-xs font-mono uppercase tracking-wider mb-1">
            Your turn — the agent is waiting
          </div>
          {pending.reason_for_fallback && (
            <p className="text-slate-300 text-sm mb-2">{pending.reason_for_fallback}</p>
          )}
          <p className="text-white font-medium mb-2">{pending.ask}</p>
          <textarea
            className="w-full rounded border border-slate-600 bg-slate-950 p-2 text-sm text-slate-100 min-h-[88px]"
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            placeholder="Type your answer…"
          />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={submitting || !answer.trim()}
              onClick={submit}
              className="rounded bg-amber-600 px-4 py-2 text-sm font-semibold text-slate-950 disabled:opacity-40"
            >
              {submitting ? "Sending…" : "Submit answer"}
            </button>
            {submitErr && <span className="text-rose-400 text-xs font-mono max-w-xl">{submitErr}</span>}
          </div>
        </div>
      )}

      <ol className="space-y-3 max-h-[480px] overflow-y-auto pr-1">
        {steps.length === 0 && (
          <li className="text-slate-500 text-sm italic">No turns yet — start the agent to see steps here.</li>
        )}
        {steps.map((t, idx) => (
          <li
            key={`guided-${idx}-${t.step}-${t.action.kind}`}
            className="rounded-lg border border-slate-800 bg-slate-950/50 p-3"
          >
            <div className="text-xs font-mono text-slate-500 mb-1">
              #{t.step} · {t.type}
            </div>
            <div className="text-sm font-medium text-slate-200 mb-1">{stepTitle(t)}</div>
            <p className="text-slate-400 text-sm leading-snug whitespace-pre-wrap">{t.reason}</p>
            {t.action.kind === "TOOL_CALL" && (
              <pre className="mt-2 text-[11px] text-sky-300/90 overflow-x-auto font-mono bg-slate-900/80 p-2 rounded border border-slate-800/80">
                {JSON.stringify((t.action as { args?: unknown }).args ?? {}, null, 2)}
              </pre>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
