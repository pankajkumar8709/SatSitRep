import { Building2, Hospital, Wrench } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { useBridges, useCutoff, useEvent } from "../api/hooks";
import type { BridgeItem, CutoffItem } from "../api/types";
import { formatDate, formatNumber } from "../format";
import { useLang, useT } from "../i18n";
import { useReducedMotion } from "../prefs";
import { AgentStrip } from "./AgentStrip";
import { SourceChip } from "./Source";
import { EmptyBox, ErrorBox, Skeleton, StatusBadge } from "./ui";

export function OverviewTab({ slug }: { slug: string }) {
  const t = useT();
  const { lang } = useLang();
  const ev = useEvent(slug);
  return (
    <div className="space-y-5">
      <section>
        <h3 className="text-xs uppercase tracking-wide text-mute mb-2">{t("overview.data")}</h3>
        {ev.isLoading ? <Skeleton className="h-20" /> : ev.error ? <ErrorBox error={ev.error} onRetry={() => ev.refetch()} /> : (
          <ul className="space-y-1.5 text-sm">
            {(ev.data?.scenes ?? []).map((s, i) => (
              <li key={i} className="flex justify-between gap-2 border-b border-hair/60 pb-1.5">
                <span><span className="font-semibold">{s.sensor}</span> <span className="text-mute">{s.role === "pre" ? t("map.pre") : t("map.post")}</span></span>
                <span className="font-mono text-xs text-right">{formatDate(s.acquired_at, lang)}{s.relative_orbit != null && <><br />{s.direction?.slice(0, 4)} #{s.relative_orbit}</>}</span>
              </li>
            ))}
            {!ev.data?.scenes.length && <li className="text-mute">-</li>}
          </ul>
        )}
      </section>
      <section aria-label={t("overview.legend")}>
        <h3 className="text-xs uppercase tracking-wide text-mute mb-2">{t("conf.title")}</h3>
        <ul className="space-y-1.5 text-sm">
          <li className="flex items-center gap-2"><span className="w-5 h-3 inline-block" style={{ background: "rgba(47,111,222,0.55)", border: "1px solid #7FB0FF" }} />{t("conf.high")}</li>
          <li className="flex items-center gap-2"><span className="w-5 h-3 inline-block" style={{ background: "rgba(47,111,222,0.3)", border: "1px solid #7FB0FF" }} />{t("conf.medium")}</li>
          <li className="flex items-center gap-2"><span className="w-5 h-3 inline-block" style={{ backgroundImage: "repeating-linear-gradient(135deg,#7FB0FF 0 2px,transparent 2px 6px)", border: "1px solid #7FB0FF" }} />{t("conf.low")}</li>
        </ul>
        <p className="text-xs text-mute mt-3">{t("overview.column_note")}</p>
        <p className="text-xs text-mute mt-1">{t("overview.building_note")}</p>
      </section>
      <AgentStrip slug={slug} />
      <p className="text-xs text-mute border-t border-hair pt-3">{t("overview.honest")}</p>
    </div>
  );
}

function Row({ children, selected, onClick, label }: { children: React.ReactNode; selected: boolean; onClick: () => void; label: string }) {
  const reduced = useReducedMotion();
  return (
    <motion.li layout={!reduced}>
      <button onClick={onClick} aria-pressed={selected} aria-label={label}
        className={`w-full text-left p-3 border rounded min-h-[44px] transition-colors ${selected ? "border-tealhi bg-navy2" : "border-hair bg-navy hover:border-teal"}`}>{children}</button>
    </motion.li>
  );
}

export function CutoffTab({ slug, selected, onSelect }: { slug: string; selected: string | null; onSelect: (it: CutoffItem) => void }) {
  const t = useT();
  const { lang } = useLang();
  const q = useCutoff(slug);
  if (q.isLoading) return <div className="space-y-2"><Skeleton className="h-16" /><Skeleton className="h-16" /><Skeleton className="h-16" /></div>;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const items = q.data?.items ?? [];
  const cut = items.filter((i) => i.status !== "no_road_data");
  const gap = items.filter((i) => i.status === "no_road_data");
  const nm = (i: CutoffItem) => (lang === "hi" && i.name_hi) || i.name || `#${i.settlement_id}`;
  return (
    <div>
      <div className="flex items-center justify-between mb-2"><h2 className="font-display text-xl">{t("cutoff.title")}</h2><SourceChip id={q.data?.query_id} /></div>
      {!cut.length ? <EmptyBox>{t("cutoff.empty")}</EmptyBox> : (
        <ul className="space-y-2">
          {cut.map((i) => (
            <Row key={i.settlement_id} selected={selected === `s${i.settlement_id}`} onClick={() => onSelect(i)} label={nm(i)}>
              <div className="flex items-start justify-between gap-2"><span className="font-semibold">{nm(i)}</span><StatusBadge status={i.status} /></div>
              <div className="text-sm text-mute mt-1 flex items-center gap-1"><Building2 size={14} aria-hidden />{formatNumber(i.building_count)} {t("cutoff.buildings")}</div>
              <div className="text-sm mt-1 flex flex-wrap gap-x-4">
                <span className="text-mute">{t("cutoff.before")}: <span className="text-paper num text-base">{i.pre_minutes != null ? formatNumber(i.pre_minutes) : "-"}</span> {t("unit.min")}</span>
                <span className="text-mute">{t("cutoff.after")}: <span className={`num text-base ${i.post_minutes == null ? "text-signal" : "text-paper"}`}>{i.post_minutes != null ? formatNumber(i.post_minutes) : t("status.unreachable")}</span>{i.post_minutes != null && ` ${t("unit.min")}`}</span>
              </div>
              {i.nearest_hospital && <div className="text-xs text-mute mt-1 flex items-center gap-1"><Hospital size={13} aria-hidden />{t("cutoff.hospital")}: {i.nearest_hospital}</div>}
            </Row>
          ))}
        </ul>
      )}
      {gap.length > 0 && (
        <div className="mt-5"><h3 className="text-xs uppercase tracking-wide text-mute mb-2">{t("cutoff.gap")} ({gap.length})</h3>
          <ul className="text-sm text-mute space-y-1">{gap.slice(0, 10).map((g) => <li key={g.settlement_id}>{nm(g)}</li>)}</ul></div>
      )}
    </div>
  );
}

export function BridgesTab({ slug, selected, onSelect }: { slug: string; selected: string | null; onSelect: (b: BridgeItem) => void }) {
  const t = useT();
  const sortState = useSortState();
  const q = useBridges(slug, sortState.sort, 10);
  return (
    <div>
      <div className="flex items-center justify-between mb-2"><h2 className="font-display text-xl">{t("bridges.title")}</h2><SourceChip id={q.data?.query_id} /></div>
      <div role="group" className="inline-flex border border-hair rounded overflow-hidden mb-3">
        {(["criticality", "repair"] as const).map((s) => (
          <button key={s} onClick={() => sortState.set(s)} aria-pressed={sortState.sort === s}
            className={`min-h-[44px] px-3 text-sm font-semibold ${sortState.sort === s ? "bg-teal text-white" : "bg-navy text-mute hover:text-paper"}`}>
            {s === "criticality" ? t("bridges.sort_crit") : t("bridges.sort_repair")}
          </button>
        ))}
      </div>
      {q.isLoading && <div className="space-y-2"><Skeleton className="h-20" /><Skeleton className="h-20" /><Skeleton className="h-20" /></div>}
      {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
      {q.data && !q.data.items.length && <EmptyBox>{t("bridges.empty")}</EmptyBox>}
      <ul className="space-y-2">
        {(q.data?.items ?? []).map((b) => (
          <Row key={b.bridge_id} selected={selected === `b${b.bridge_id}`} onClick={() => onSelect(b)} label={b.name}>
            <div className="flex gap-3">
              <span className="num text-2xl w-9 h-9 shrink-0 grid place-items-center bg-amber text-ink" aria-label={`#${b.rank}`}>{b.rank}</span>
              <div className="min-w-0 flex-1">
                <div className="flex items-start justify-between gap-2"><span className="font-semibold break-words">{b.name}</span><StatusBadge status={b.bridge_status} /></div>
                <div className="text-sm mt-1"><span className="text-mute">{t("bridges.isolates")} </span><span className="num text-xl">{formatNumber(b.people_isolated)}</span> <span className="text-mute">{t("bridges.proxy")}, {formatNumber(b.settlements_isolated)} {t("bridges.settlements")}</span></div>
                {b.people_restorable != null && <div className="text-sm mt-1 flex items-center gap-1 text-amber"><Wrench size={14} aria-hidden />{t("bridges.restorable")}: <span className="num text-lg">{formatNumber(b.people_restorable)}</span></div>}
              </div>
            </div>
          </Row>
        ))}
      </ul>
    </div>
  );
}

function useSortState() {
  const [sort, set] = useState<"criticality" | "repair">("criticality");
  return { sort, set };
}