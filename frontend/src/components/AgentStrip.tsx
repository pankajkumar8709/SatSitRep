import { motion } from "motion/react";
import { useAgentEvents } from "../api/hooks";
import { useT } from "../i18n";
import { useReducedMotion } from "../prefs";
import { Skeleton } from "./ui";

const DOT: Record<string, string> = { ok: "bg-tealhi", started: "bg-mute", retry: "bg-amber", failed: "bg-signal" };

export function AgentStrip({ slug }: { slug: string }) {
  const t = useT();
  const q = useAgentEvents(slug);
  const reduced = useReducedMotion();
  if (q.isLoading) return <Skeleton className="h-24" />;
  const rows = (q.data ?? []).filter((e) => e.status !== "started");
  if (!rows.length) return null;
  return (
    <section aria-label={t("overview.agent")}>
      <h3 className="text-xs uppercase tracking-wide text-mute mb-2">{t("overview.agent")}</h3>
      <ol className="border-l border-hair ml-1.5 space-y-2">
        {rows.map((e, i) => (
          <motion.li key={i} className="pl-3 relative" initial={reduced ? false : { opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: reduced ? 0 : i * 0.04, duration: 0.24, ease: [0.2, 0.8, 0.2, 1] }}>
            <span className={`absolute -left-[5px] top-1.5 w-2.5 h-2.5 rounded-full ${DOT[e.status] ?? "bg-mute"}`} aria-hidden />
            <div className="text-sm"><span className="font-semibold capitalize">{e.agent}</span> <span className="text-mute">{e.step.replace("_", " ")}</span>
              <span className="sr-only"> {e.status}</span>{e.duration_ms != null && <span className="font-mono text-xs text-mute"> {(e.duration_ms / 1000).toFixed(1)}s</span>}</div>
            {e.message && <div className="text-xs text-mute font-mono break-words">{e.message}</div>}
          </motion.li>
        ))}
      </ol>
    </section>
  );
}