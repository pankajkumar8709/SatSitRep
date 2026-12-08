import { AlertTriangle, CheckCircle2, CircleSlash, Clock, Loader2, ShieldAlert, Waves, XOctagon } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiFailure, onWaking } from "../api/client";
import { useLang, useT, type Key } from "../i18n";

export function Skeleton({ className = "" }: { className?: string }) { return <div className={`skeleton ${className}`} aria-hidden="true" />; }

export function BrandMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" fill="#07131F" /><path d="M3 22 L10 12 L15 18 L21 8 L29 22 Z" fill="none" stroke="#37C2CC" strokeWidth="1.6" />
      <path d="M3 26 H29" stroke="#2F6FDE" strokeWidth="2.4" /><rect x="19" y="3" width="3" height="9" fill="#F28C28" />
    </svg>
  );
}

export function Brand() {
  const t = useT();
  return (
    <Link to="/" className="flex items-center gap-2 no-underline text-paper" aria-label={t("nav.home")}>
      <BrandMark /><span className="font-display text-2xl font-semibold tracking-wide">{t("app.name")}</span>
    </Link>
  );
}

export function LangToggle() {
  const { lang, setLang, t } = useLang();
  return (
    <div role="group" aria-label={t("lang.label")} className="inline-flex border border-hair rounded overflow-hidden">
      {(["en", "hi"] as const).map((l) => (
        <button key={l} onClick={() => setLang(l)} aria-pressed={lang === l} lang={l}
          className={`min-h-[44px] min-w-[52px] px-3 text-sm font-semibold ${lang === l ? "bg-teal text-white" : "bg-navy text-mute hover:text-paper"}`}>
          {l === "en" ? "EN" : "हिन्दी"}
        </button>
      ))}
    </div>
  );
}

const STATUS: Record<string, { key: Key; cls: string; icon: ReactNode }> = {
  unreachable: { key: "status.unreachable", cls: "text-signal border-signal", icon: <XOctagon size={14} aria-hidden /> },
  delayed: { key: "status.delayed", cls: "text-amber border-amber", icon: <Clock size={14} aria-hidden /> },
  no_road_data: { key: "status.no_road_data", cls: "text-mute border-hair", icon: <CircleSlash size={14} aria-hidden /> },
  likely_impacted: { key: "status.likely_impacted", cls: "text-signal border-signal", icon: <AlertTriangle size={14} aria-hidden /> },
  confirmed_destroyed: { key: "status.confirmed_destroyed", cls: "text-signal border-signal", icon: <ShieldAlert size={14} aria-hidden /> },
  operational: { key: "status.operational", cls: "text-tealhi border-teal", icon: <CheckCircle2 size={14} aria-hidden /> },
};

/** Severity is always icon plus text, never colour alone. */
export function StatusBadge({ status }: { status: string }) {
  const t = useT();
  const s = STATUS[status] ?? STATUS.no_road_data;
  return <span className={`inline-flex items-center gap-1 border rounded px-1.5 py-0.5 text-xs font-semibold ${s.cls}`}>{s.icon}{t(s.key)}</span>;
}

export function Spinner({ label }: { label?: string }) {
  return <span className="inline-flex items-center gap-2 text-mute" role="status"><Loader2 className="animate-spin" size={18} aria-hidden />{label}</span>;
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const t = useT();
  const e = error instanceof ApiFailure ? error : null;
  return (
    <div role="alert" className="plate p-4" data-tone="red">
      <div className="flex items-start gap-2"><AlertTriangle className="text-signal shrink-0 mt-0.5" size={18} aria-hidden />
        <div><p className="font-semibold">{e?.message ?? t("state.error")}</p>{e?.action && <p className="text-mute text-sm mt-1">{e.action}</p>}</div></div>
      {onRetry && <button className="btn mt-3" onClick={onRetry}>{t("state.retry")}</button>}
    </div>
  );
}

export function EmptyBox({ children }: { children: ReactNode }) {
  return <div className="plate p-4 text-mute flex items-start gap-2"><Waves size={18} className="shrink-0 mt-0.5" aria-hidden />{children}</div>;
}

/** Shown when a request takes over 4 s: free hosting may be asleep. */
export function WakingBanner() {
  const t = useT();
  const [w, setW] = useState(false);
  useEffect(() => onWaking(setW), []);
  if (!w) return null;
  return (
    <div role="status" aria-live="polite" className="fixed top-0 inset-x-0 z-50 bg-amber text-ink px-4 py-2 flex items-center gap-3 text-sm font-semibold">
      <Loader2 className="animate-spin" size={18} aria-hidden />{t("state.waking")}
      <span className="flex-1 h-1 bg-ink/20 rounded overflow-hidden"><span className="block h-full w-1/3 bg-ink animate-[sweep_1.4s_linear_infinite]" /></span>
    </div>
  );
}