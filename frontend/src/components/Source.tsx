import { X } from "lucide-react";
import { createContext, useContext, useState, type ReactNode } from "react";
import { useQueryRecord } from "../api/hooks";
import { useT } from "../i18n";
import { ErrorBox, Skeleton } from "./ui";

const Ctx = createContext<(id: number) => void>(() => undefined);

export function SourceProvider({ children }: { children: ReactNode }) {
  const [id, setId] = useState<number | null>(null);
  return <Ctx.Provider value={setId}>{children}{id != null && <SourceSheet id={id} onClose={() => setId(null)} />}</Ctx.Provider>;
}

/** Small tappable chip next to every number. Opens the SQL that produced it. */
export function SourceChip({ id, label }: { id: number | null | undefined; label?: string }) {
  const open = useContext(Ctx);
  const t = useT();
  if (id == null) return null;
  return (
    <button type="button" className="chip" onClick={() => open(id)} aria-label={`${t("source.title")} ${id}`}>{label ?? `Q${id}`}</button>
  );
}

function SourceSheet({ id, onClose }: { id: number; onClose: () => void }) {
  const t = useT();
  const q = useQueryRecord(id);
  return (
    <div className="fixed inset-0 z-[60] flex justify-end" role="dialog" aria-modal="true" aria-label={t("source.title")}>
      <button className="absolute inset-0 bg-ink/70" aria-label={t("source.close")} onClick={onClose} />
      <div className="relative w-full max-w-[560px] bg-navy border-l border-hair h-full overflow-auto p-4">
        <div className="flex items-center justify-between mb-3">
          <h2 className="font-display text-2xl">{t("source.title")} <span className="font-mono text-tealhi text-base">Q{id}</span></h2>
          <button className="btn" onClick={onClose} aria-label={t("source.close")}><X size={18} /></button>
        </div>
        {q.isLoading && <div className="space-y-2" aria-label={t("source.loading")}><Skeleton className="h-24" /><Skeleton className="h-40" /></div>}
        {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
        {q.data && (
          <>
            <p className="text-mute text-sm mb-1">{q.data.purpose}</p>
            <h3 className="text-xs uppercase tracking-wide text-mute mt-3 mb-1">{t("source.sql")}</h3>
            <pre className="font-mono text-sm bg-ink border border-hair rounded p-3 whitespace-pre-wrap break-words">{q.data.sql}</pre>
            <h3 className="text-xs uppercase tracking-wide text-mute mt-4 mb-1">{t("source.rows")} ({q.data.result.row_count})</h3>
            <div className="overflow-auto border border-hair rounded">
              <table className="w-full text-sm font-mono">
                <thead><tr>{q.data.result.columns.map((c) => <th key={c} className="text-left px-2 py-1 bg-navy2 border-b border-hair">{c}</th>)}</tr></thead>
                <tbody>{q.data.result.rows.slice(0, 50).map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className="px-2 py-1 border-b border-hair/60">{String(c ?? "")}</td>)}</tr>)}</tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
}