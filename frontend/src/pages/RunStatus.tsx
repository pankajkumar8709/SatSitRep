import { CheckCircle2, Circle, Loader2, RotateCcw, XCircle } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { post } from "../api/client";
import { useRun } from "../api/hooks";
import { Brand, ErrorBox, LangToggle, Skeleton } from "../components/ui";
import { useLang, type Key } from "../i18n";

const STEPS = ["find_scenes", "download", "map_flood", "impact", "network", "validate", "debris", "done"] as const;

export default function RunStatus() {
  const { id = "0" } = useParams();
  const { t, lang } = useLang();
  const q = useRun(Number(id));
  const run = q.data;
  const last = (step: string) => [...(run?.events ?? [])].reverse().find((e) => e.step === step && e.status !== "started");
  const failedStep = run?.events.find((e) => e.status === "failed");
  return (
    <div className="min-h-full contour">
      <header className="bg-navy border-b border-hair flex items-center gap-3 px-3 py-2"><Brand /><span className="flex-1" /><LangToggle /></header>
      <main className="max-w-[640px] mx-auto px-4 py-10">
        <h1 className="font-display text-4xl mb-6">{t("run.title")} #{id}</h1>
        {q.isLoading && <Skeleton className="h-64" />}
        {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
        {run && (
          <>
            <ol className="space-y-2">
              {STEPS.map((s) => {
                const e = s === "done" ? (run.status === "done" ? { status: "ok" as const, message: "", duration_ms: null } : undefined) : last(s);
                const active = !e && run.status === "running" && STEPS.findIndex((x) => !(x === "done" ? run.status === "done" : last(x))) === STEPS.indexOf(s);
                return (
                  <li key={s} className="plate p-3 flex items-start gap-3">
                    {e?.status === "ok" ? <CheckCircle2 className="text-tealhi" aria-hidden /> : e?.status === "failed" ? <XCircle className="text-signal" aria-hidden /> : active ? <Loader2 className="animate-spin text-amber" aria-hidden /> : <Circle className="text-hair" aria-hidden />}
                    <div className="min-w-0"><div className="font-semibold">{t(`run.step.${s}` as Key)}</div>
                      {e?.message && <div className="text-xs font-mono text-mute break-words">{e.message}{e.duration_ms != null && ` (${(e.duration_ms / 1000).toFixed(1)}s)`}</div>}</div>
                  </li>
                );
              })}
            </ol>
            {run.status === "failed" && (
              <div className="mt-4" role="alert"><p className="text-signal font-semibold">{t("run.failed")} {failedStep?.step}</p>
                <button className="btn mt-2" onClick={async () => { await post(`/runs/${id}/retry`, {}); q.refetch(); }}><RotateCcw size={16} aria-hidden />{t("run.retry")}</button></div>
            )}
            {run.status === "done" && <Link to={`/e/${run.slug}?lang=${lang}`} className="btn btn-primary mt-4">{t("run.open")}</Link>}
          </>
        )}
      </main>
    </div>
  );
}