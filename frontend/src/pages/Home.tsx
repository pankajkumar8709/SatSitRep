import { ArrowRight, BookOpen, PenLine } from "lucide-react";
import { motion } from "motion/react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { LIVE_ENABLED, post } from "../api/client";
import { useEvents } from "../api/hooks";
import type { EventSummary } from "../api/types";
import { SourceChip } from "../components/Source";
import { Brand, EmptyBox, ErrorBox, LangToggle, Skeleton } from "../components/ui";
import { formatDate, formatNumber } from "../format";
import { useLang } from "../i18n";
import { MapView, type Bbox } from "../map/MapView";
import { hasWebGL, useLite, useReducedMotion } from "../prefs";

const NO_LAYERS = { flood: false, roads: false, bridges: false, buildings: false, settlements: false, hospitals: false, debris: false, reach: false };
const FALLBACK_BBOX: Bbox = [88.4, 27.18, 88.7, 27.5];

function EventCard({ e, onHover, i }: { e: EventSummary; onHover: () => void; i: number }) {
  const { t, lang } = useLang();
  const reduced = useReducedMotion();
  const name = (lang === "hi" && e.name_hi) || e.name;
  return (
    <motion.article className="plate p-4" onMouseEnter={onHover} onFocus={onHover} initial={reduced ? false : { opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: reduced ? 0 : 0.1 * i, duration: 0.24, ease: [0.2, 0.8, 0.2, 1] }}>
      <p className="text-xs uppercase tracking-wide text-mute">{e.region} · {t("event.date")} {formatDate(e.event_date, lang)}</p>
      <h3 className="font-display text-2xl leading-tight mt-0.5">{name}</h3>
      {e.stats ? (
        <div className="flex gap-6 mt-3">
          <div><div className="text-[11px] uppercase text-mute">{t("stat.flooded_km2")}</div><div className="num text-3xl">{formatNumber(e.stats.flooded_km2, "km2")} <span className="text-sm text-mute font-sans">{t("unit.km2")}</span></div></div>
          <div><div className="text-[11px] uppercase text-mute">{t("stat.unreachable_settlements")}</div><div className="num text-3xl text-signal">{formatNumber(e.stats.unreachable_settlements)}</div></div>
          <div className="self-end"><SourceChip id={e.stats.query_id} /></div>
        </div>
      ) : <p className="text-mute text-sm mt-3">{e.status}</p>}
      <Link to={`/e/${e.slug}?lang=${lang}`} className={`btn btn-primary mt-4 ${e.status !== "ready" ? "pointer-events-none opacity-50" : ""}`} aria-disabled={e.status !== "ready"}>{t("home.open")}<ArrowRight size={16} aria-hidden /></Link>
    </motion.article>
  );
}

function DrawPanel({ bbox, onCancel }: { bbox: Bbox | null; onCancel: () => void }) {
  const { t } = useLang();
  const nav = useNavigate();
  const [name, setName] = useState("");
  const [date, setDate] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    if (!bbox || !name || !date) return;
    try { const r = await post<{ run_id: number }>("/runs", { name, event_date: date, bbox }); nav(`/runs/${r.run_id}`); }
    catch (e: any) { setErr(e?.message ?? "Failed"); }
  };
  return (
    <div className="plate p-4 space-y-3">
      <h3 className="font-display text-xl">{t("live.title")}</h3>
      <p className="text-sm text-mute">{t("live.hint")}</p>
      <label className="block text-sm">{t("live.name")}<input className="mt-1 w-full bg-ink border border-hair rounded px-3 min-h-[44px]" value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label className="block text-sm">{t("live.date")}<input type="date" className="mt-1 w-full bg-ink border border-hair rounded px-3 min-h-[44px]" value={date} onChange={(e) => setDate(e.target.value)} /></label>
      {bbox && <p className="font-mono text-xs text-mute">{bbox.map((v) => v.toFixed(3)).join(", ")}</p>}
      {err && <p className="text-signal text-sm" role="alert">{err}</p>}
      <div className="flex gap-2"><button className="btn btn-primary" disabled={!bbox || !name || !date} onClick={run}>{t("live.run")}</button><button className="btn" onClick={onCancel}>{t("live.cancel")}</button></div>
    </div>
  );
}

export default function Home() {
  const { t, lang } = useLang();
  const q = useEvents();
  const { lite } = useLite();
  const webgl = useMemo(hasWebGL, []);
  const [hero, setHero] = useState<string | null>(null);
  const [mapFailed, setMapFailed] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const [drawn, setDrawn] = useState<Bbox | null>(null);
  const events = q.data ?? [];
  const heroEv = events.find((e) => e.slug === hero) ?? events[0];
  const bbox = (heroEv?.bbox as Bbox | undefined) ?? FALLBACK_BBOX;

  return (
    <div className="min-h-full">
      <div className="md:flex md:h-[100svh] md:min-h-[640px]">
        <section className="md:w-[500px] md:shrink-0 bg-navy border-r border-hair flex flex-col md:overflow-auto order-2 md:order-1">
          <div className="flex items-center justify-between p-4"><Brand /><LangToggle /></div>
          <div className="px-4 pb-6 flex-1">
            <p className="text-xs uppercase tracking-[0.14em] text-tealhi font-semibold">{t("app.tagline")}</p>
            <h1 className="font-display text-[44px] leading-[1.02] mt-2">{t("home.title")}</h1>
            <p className="text-mute mt-3 max-w-[44ch]">{t("home.sub")}</p>
            <h2 className="text-xs uppercase tracking-wide text-mute mt-7 mb-2">{t("home.events")}</h2>
            <div className="space-y-3">
              {q.isLoading && [0, 1].map((i) => <Skeleton key={i} className="h-[170px]" />)}
              {q.error && <ErrorBox error={q.error} onRetry={() => q.refetch()} />}
              {q.data && !events.length && <EmptyBox>{t("home.no_events")}</EmptyBox>}
              {events.map((e, i) => <EventCard key={e.slug} e={e} i={i} onHover={() => setHero(e.slug)} />)}
              {drawing ? <DrawPanel bbox={drawn} onCancel={() => { setDrawing(false); setDrawn(null); }} /> : (
                <div>
                  <button className="btn" disabled={!LIVE_ENABLED} onClick={() => setDrawing(true)}><PenLine size={16} aria-hidden />{t("home.draw")}</button>
                  {!LIVE_ENABLED && <p className="text-xs text-mute mt-1.5">{t("home.draw_disabled")}</p>}
                </div>
              )}
            </div>
            <Link to={`/about?lang=${lang}`} className="inline-flex items-center gap-2 mt-6 text-tealhi underline min-h-[44px]"><BookOpen size={16} aria-hidden />{t("nav.method")}</Link>
          </div>
        </section>
        <section className="relative h-[42svh] md:h-auto md:flex-1 order-1 md:order-2 contour bg-ink" aria-hidden={!drawing}>
          {webgl && !mapFailed && (
            <MapView mode={drawing ? "workspace" : "hero"} bbox={bbox} lang={lang} lite={lite} terrain3d={!lite} satellite={false} visible={NO_LAYERS} data={{}}
              drawMode={drawing} onDrawn={setDrawn} onFail={() => setMapFailed(true)} />
          )}
          <div className="absolute bottom-3 right-3 bg-navy/95 border border-hair px-3 py-1.5 text-xs text-mute max-w-[320px]">{t("home.limits")}</div>
        </section>
      </div>

      <section className="contour border-t border-hair px-4 py-12 md:px-10" aria-labelledby="how">
        <h2 id="how" className="font-display text-3xl mb-6">{t("home.how")}</h2>
        <ol className="grid gap-4 md:grid-cols-4">
          {([1, 2, 3, 4] as const).map((n) => (
            <li key={n} className="plate p-4">
              <span className="num text-5xl text-tealhi">{n}</span>
              <h3 className="font-display text-xl mt-1">{t(`home.step${n}.t` as const)}</h3>
              <p className="text-mute text-sm mt-1">{t(`home.step${n}.d` as const)}</p>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}