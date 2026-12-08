import { ArrowLeft, Building2, ChevronUp, FileText, Layers, MessageSquare, Mountain, Play, Satellite, ScanSearch, Zap } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useBridges, useCutoff, useEvent, useLayer, useReach, useStats } from "../api/hooks";
import type { BridgeItem, CutoffItem, LayerName } from "../api/types";
import { CopilotDrawer } from "../components/Copilot";
import { BridgesTab, CutoffTab, OverviewTab } from "../components/Panels";
import { GaugePlate } from "../components/GaugePlate";
import { Brand, ErrorBox, LangToggle, Skeleton } from "../components/ui";
import { formatDate } from "../format";
import { useLang } from "../i18n";
import { MapView, type Bbox, type Pick } from "../map/MapView";
import { hasWebGL, useLite, useMedia } from "../prefs";

const ALL: LayerName[] = ["flood", "roads", "bridges", "settlements", "hospitals", "buildings", "debris", "reach"];
const DEFAULT_ON: LayerName[] = ["flood", "roads", "bridges", "settlements", "hospitals"];
const SNAPS = ["96px", "46vh", "86vh"];
type Tab = "overview" | "cutoff" | "bridges";

export default function Workspace() {
  const { slug = "" } = useParams();
  const { t, lang } = useLang();
  const [sp, setSp] = useSearchParams();
  const { lite, setLite } = useLite();
  const isMobile = useMedia("(max-width: 767px)");
  const webgl = useMemo(hasWebGL, []);

  const tab = (["overview", "cutoff", "bridges"].includes(sp.get("tab") ?? "") ? sp.get("tab") : "overview") as Tab;
  const copilotOpen = sp.get("copilot") === "1";
  const sel = sp.get("sel");
  const layersParam = sp.get("layers");
  const on = useMemo(() => new Set<LayerName>(layersParam ? (layersParam.split(",").filter((x) => ALL.includes(x as LayerName)) as LayerName[]) : DEFAULT_ON), [layersParam]);
  const update = useCallback((mut: (n: URLSearchParams) => void) => { const n = new URLSearchParams(sp); mut(n); setSp(n, { replace: true }); }, [sp, setSp]);

  const [terrain3d, setTerrain3d] = useState(true);
  const [satellite, setSatellite] = useState(false);
  const [phase, setPhase] = useState<"pre" | "post">("post");
  const [revealKey, setRevealKey] = useState(0);
  const [scanX, setScanX] = useState<number | null>(null);
  const [fly, setFly] = useState<{ lon: number; lat: number; zoom?: number; key: number } | null>(null);
  const [place, setPlace] = useState<{ lon: number; lat: number } | null>(null);
  const [snap, setSnap] = useState(1);
  const [mapFailed, setMapFailed] = useState(false);
  const [ctlOpen, setCtlOpen] = useState(true);
  const [focus, setFocus] = useState<string | null>(null);

  const ev = useEvent(slug);
  const stats = useStats(slug);
  const cut = useCutoff(slug);
  const bridgesTop = useBridges(slug, "criticality", 10);
  const visible = useMemo(() => Object.fromEntries(ALL.map((l) => [l, on.has(l) && ((l !== "flood" && l !== "debris") || phase === "post")])) as Record<LayerName, boolean>, [on, phase]);
  const q = {
    flood: useLayer(slug, "flood", on.has("flood")), roads: useLayer(slug, "roads", on.has("roads")), bridges: useLayer(slug, "bridges", on.has("bridges")),
    settlements: useLayer(slug, "settlements", on.has("settlements")), hospitals: useLayer(slug, "hospitals", on.has("hospitals")), buildings: useLayer(slug, "buildings", on.has("buildings")),
    debris: useLayer(slug, "debris", on.has("debris")), reach: useReach(slug, phase, on.has("reach")),
  };
  const data = useMemo(() => ({ flood: q.flood.data, roads: q.roads.data, bridges: q.bridges.data, settlements: q.settlements.data, hospitals: q.hospitals.data, buildings: q.buildings.data, debris: q.debris.data, reach: on.has("reach") ? q.reach.data : undefined }),
    [q.flood.data, q.roads.data, q.bridges.data, q.settlements.data, q.hospitals.data, q.buildings.data, q.debris.data, q.reach.data, on]);
  const loading = Object.values(q).some((x) => x.isFetching);

  // play the reveal once when flood data first arrives
  const floodReady = !!q.flood.data;
  useEffect(() => { if (floodReady) setRevealKey((k) => k || 1); }, [floodReady]);

  const selCut = cut.data?.items.find((i) => sel === `s${i.settlement_id}`) ?? null;
  const selBridge = bridgesTop.data?.items.find((b) => sel === `b${b.bridge_id}`) ?? null;
  const selPoint = selCut ? { lon: selCut.lon, lat: selCut.lat } : selBridge ? { lon: selBridge.lon, lat: selBridge.lat } : place;

  const flyTo = (lon: number, lat: number, zoom = 13.5) => setFly((f) => ({ lon, lat, zoom, key: (f?.key ?? 0) + 1 }));
  const pickCut = (i: CutoffItem) => { setPlace(null); update((n) => { n.set("sel", `s${i.settlement_id}`); }); flyTo(i.lon, i.lat, 13); if (isMobile) setSnap(0); };
  const pickBridge = (b: BridgeItem) => { setPlace(null); update((n) => { n.set("sel", `b${b.bridge_id}`); }); flyTo(b.lon, b.lat, 14); if (isMobile) setSnap(0); };
  const onPick = (p: Pick) => {
    if (p.kind === "settlement" && p.props.settlement_id != null) update((n) => { n.set("sel", `s${p.props.settlement_id}`); n.set("tab", "cutoff"); });
    if (p.kind === "bridge" && p.props.bridge_id != null) update((n) => { n.set("sel", `b${p.props.bridge_id}`); n.set("tab", "bridges"); });
  };
  const toggleLayer = (l: LayerName) => update((n) => { const s = new Set(on); if (s.has(l)) s.delete(l); else s.add(l); n.set("layers", [...s].join(",")); });
  const setTab = (x: Tab) => update((n) => { n.set("tab", x); });
  const bb = ev.data?.bbox as Bbox | undefined;
  const statCard = (key: string, layer: LayerName, tabTo?: Tab) => () => {
    setFocus(key);
    if (!on.has(layer)) toggleLayer(layer);
    if (tabTo) setTab(tabTo);
    if (bb) flyTo((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2, 10.5);
  };
  const s = stats.data;
  const post = ev.data?.scenes.find((x) => x.sensor === "S1" && x.role === "post");
  const name = ev.data ? ((lang === "hi" && ev.data.name_hi) || ev.data.name) : "";

  if (ev.error) return <div className="p-6 max-w-xl mx-auto"><ErrorBox error={ev.error} onRetry={() => ev.refetch()} /><Link to="/" className="btn mt-4">{t("nav.back")}</Link></div>;

  const panel = (
    <>
      <div role="tablist" className="flex border-b border-hair shrink-0">
        {(["overview", "cutoff", "bridges"] as Tab[]).map((x) => (
          <button key={x} role="tab" aria-selected={tab === x} onClick={() => { setTab(x); if (isMobile && snap === 0) setSnap(1); }}
            className={`flex-1 min-h-[48px] font-semibold border-b-2 ${tab === x ? "border-tealhi text-paper" : "border-transparent text-mute hover:text-paper"}`}>{t(`tab.${x}` as const)}</button>
        ))}
      </div>
      <div className="flex-1 overflow-auto p-3" role="tabpanel">
        {tab === "overview" && <OverviewTab slug={slug} />}
        {tab === "cutoff" && <CutoffTab slug={slug} selected={sel} onSelect={pickCut} />}
        {tab === "bridges" && <BridgesTab slug={slug} selected={sel} onSelect={pickBridge} />}
      </div>
    </>
  );

  return (
    <div className="h-full flex flex-col">
      <header className="shrink-0 bg-navy border-b border-hair flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 min-h-[56px]">
        <Link to={`/?lang=${lang}`} className="btn !px-3" aria-label={t("nav.back")}><ArrowLeft size={18} /></Link>
        <div className="hidden sm:block"><Brand /></div>
        <div className="min-w-0 flex-1">
          <h1 className="font-display text-xl sm:text-2xl leading-tight truncate">{ev.isLoading ? <Skeleton className="h-6 w-56" /> : name}</h1>
          {post && <p className="text-xs text-mute font-mono">S1 {formatDate(ev.data?.scenes.find((x) => x.sensor === "S1" && x.role === "pre")?.acquired_at, lang)} to {formatDate(post.acquired_at, lang)}</p>}
        </div>
        <button className={`btn ${copilotOpen ? "btn-primary" : ""}`} onClick={() => update((n) => { if (copilotOpen) n.delete("copilot"); else n.set("copilot", "1"); })} aria-pressed={copilotOpen}>
          <MessageSquare size={16} aria-hidden /><span className="hidden sm:inline">{t("copilot.title")}</span></button>
        <Link className="btn" to={`/e/${slug}/sitrep?lang=${lang}`}><FileText size={16} aria-hidden /><span className="hidden sm:inline">{t("sitrep.title")}</span></Link>
        <Link className="btn" to={`/e/${slug}/validate?lang=${lang}`}><ScanSearch size={16} aria-hidden /><span className="hidden lg:inline">{t("validate.title")}</span></Link>
        <LangToggle />
      </header>

      <section aria-label="Key figures" className="shrink-0 bg-ink border-b border-hair px-3 py-2 flex gap-2 overflow-x-auto snap-x">
        {stats.isLoading || !s ? [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[92px] min-w-[172px] flex-1" />) : (
          <>
            <GaugePlate label={t("stat.flooded_km2")} value={s.flooded_km2} unit="km2" unitLabel={t("unit.km2")} queryId={s.query_id} active={focus === "f"} onClick={statCard("f", "flood")} lite={lite} />
            <GaugePlate label={t("stat.damaged_road_km")} value={s.damaged_road_km} unit="km" unitLabel={t("unit.km")} queryId={s.query_id} tone="red" active={focus === "r"} onClick={statCard("r", "roads")} lite={lite} />
            <GaugePlate label={t("stat.affected_buildings")} value={s.affected_buildings} queryId={s.query_id} tone="red" active={focus === "b"} onClick={statCard("b", "buildings")} lite={lite} />
            <GaugePlate label={t("stat.flooded_bridges")} value={s.flooded_bridges} queryId={s.query_id} tone="amber" active={focus === "g"} onClick={statCard("g", "bridges", "bridges")} lite={lite} />
          </>
        )}
      </section>
      <div className="h-0.5 shrink-0 bg-ink overflow-hidden" aria-hidden={!loading}>{loading && <div className="h-full w-1/3 bg-tealhi animate-[sweep_1.2s_linear_infinite]" role="progressbar" />}</div>

      <div className="relative flex-1 min-h-0 md:flex">
        {!isMobile && <aside className="w-[360px] shrink-0 bg-navy border-r border-hair flex flex-col min-h-0">{panel}</aside>}

        <main className="relative flex-1 min-w-0 h-full">
          {webgl && !mapFailed && bb ? (
            <MapView mode="workspace" bbox={bb} lang={lang} lite={lite} terrain3d={terrain3d && !lite} satellite={satellite} visible={visible} data={data}
              route={selCut?.route ?? null} selection={selPoint} flyTo={fly} revealKey={revealKey} onPick={onPick} onScanX={setScanX} onFail={() => setMapFailed(true)} />
          ) : (
            <div className="absolute inset-0 grid place-items-center contour p-6 text-center text-mute">{t("map.no_webgl")}</div>
          )}
          <div className="absolute left-2 bottom-8 z-10 w-[230px] space-y-2 pointer-events-none">
            {on.has("debris") && phase === "post" && (q.debris.data?.features.length ?? 0) > 0 && (
              <div className="plate p-2 text-xs pointer-events-auto" role="note">
                <div className="font-semibold text-mute uppercase mb-1">{t("debris.title")}</div>
                <p className="text-mute">{t("debris.note")}</p>
              </div>
            )}
            {on.has("reach") && (q.reach.data?.features.length ?? 0) > 0 && (
              <div className="plate p-2 text-xs pointer-events-auto" role="note">
                <div className="font-semibold uppercase text-mute mb-1">{t("reach.title")}</div>
                <ul className="space-y-0.5">
                  {[...(q.reach.data?.features ?? [])].map((f) => Number(f.properties?.minutes)).sort((a, b) => a - b).map((m) => (
                    <li key={m} className="flex items-center gap-2"><span className="w-4 h-3 inline-block" style={{ background: m <= 15 ? "#2FB5A3" : m <= 30 ? "#8CC152" : m <= 60 ? "#E8C547" : m <= 120 ? "#E8883A" : "#C0504D", opacity: 0.8 }} />{t("reach.within")} {m} {t("reach.min")}</li>
                  ))}
                </ul>
                <p className="text-mute mt-1">{t("reach.note")}</p>
              </div>
            )}
          </div>
          {scanX != null && <div className="scan" style={{ left: scanX }} aria-hidden />}

          <div className="absolute top-2 left-2 z-10 max-w-[calc(100%-64px)]">
            <button className="btn !min-h-[44px] bg-navy" onClick={() => setCtlOpen((o) => !o)} aria-expanded={ctlOpen}><Layers size={16} aria-hidden />{t("layers.title")}<ChevronUp size={14} className={ctlOpen ? "" : "rotate-180"} aria-hidden /></button>
            {ctlOpen && (
              <div className="plate p-2 mt-1 space-y-2 w-[250px]">
                <div className="flex flex-wrap gap-1.5">
                  {ALL.map((l) => (
                    <button key={l} onClick={() => toggleLayer(l)} aria-pressed={on.has(l)} className={`min-h-[44px] px-2.5 text-sm border rounded font-medium ${on.has(l) ? "border-tealhi bg-teal/30 text-paper" : "border-hair text-mute"}`}>{t(`layer.${l}` as const)}</button>
                  ))}
                </div>
                <div className="flex gap-1.5 flex-wrap">
                  <button className={`btn !px-2.5 text-sm ${!satellite ? "btn-primary" : ""}`} onClick={() => setSatellite(false)} aria-pressed={!satellite}><Mountain size={15} aria-hidden />{t("map.terrain")}</button>
                  <button className={`btn !px-2.5 text-sm ${satellite ? "btn-primary" : ""}`} onClick={() => setSatellite(true)} aria-pressed={satellite}><Satellite size={15} aria-hidden />{t("map.satellite")}</button>
                  <button className={`btn !px-2.5 text-sm ${terrain3d && !lite ? "btn-primary" : ""}`} onClick={() => setTerrain3d((v) => !v)} aria-pressed={terrain3d} disabled={lite}><Building2 size={15} aria-hidden />{t("map.3d")}</button>
                  <button className={`btn !px-2.5 text-sm ${lite ? "btn-primary" : ""}`} onClick={() => setLite(!lite)} aria-pressed={lite}><Zap size={15} aria-hidden />{t("map.lite")}</button>
                </div>
                <div className="flex gap-1.5">
                  <button className={`btn !px-2.5 text-sm flex-1 ${phase === "pre" ? "btn-primary" : ""}`} onClick={() => setPhase("pre")} aria-pressed={phase === "pre"}>{t("map.pre")}</button>
                  <button className={`btn !px-2.5 text-sm flex-1 ${phase === "post" ? "btn-primary" : ""}`} onClick={() => { setPhase("post"); setRevealKey((k) => k + 1); }} aria-pressed={phase === "post"}><Play size={14} aria-hidden />{t("map.post")}</button>
                </div>
              </div>
            )}
          </div>
        </main>

        {copilotOpen && (
          <div className={isMobile ? "fixed inset-0 z-40 bg-navy" : "w-[400px] shrink-0 min-h-0"}>
            <CopilotDrawer slug={slug} onClose={() => update((n) => n.delete("copilot"))}
              onPlace={(lon, lat) => { setPlace({ lon, lat }); update((n) => n.delete("sel")); flyTo(lon, lat, 13.5); if (isMobile) update((n) => n.delete("copilot")); }} />
          </div>
        )}

        {isMobile && (
          <aside className="fixed inset-x-0 bottom-0 z-30 bg-navy border-t border-hair flex flex-col transition-[height] duration-[240ms]" style={{ height: SNAPS[snap] }}>
            <button className="h-7 shrink-0 grid place-items-center" onClick={() => setSnap((snap + 1) % 3)} aria-label={t("a11y.sheet")}><span className="w-10 h-1 bg-hair rounded" /></button>
            {panel}
          </aside>
        )}
      </div>
    </div>
  );
}