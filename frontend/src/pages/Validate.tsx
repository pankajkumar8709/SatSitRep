import { center } from "@turf/turf";
import type { Map as MlMap } from "maplibre-gl";
import { ArrowLeft, Crosshair } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Feature, FeatureCollection, Geometry } from "geojson";
import { useAgentEvents, useEvent, useLayer, useValidation } from "../api/hooks";
import { SourceChip } from "../components/Source";
import { Brand, EmptyBox, ErrorBox, LangToggle, Skeleton } from "../components/ui";
import { useLang, type Key } from "../i18n";
import { MapView, type Bbox } from "../map/MapView";
import { useLite } from "../prefs";

const OFF = { flood: true, roads: false, bridges: false, buildings: false, settlements: false, hospitals: false, debris: false, reach: false };

function toFc(g: Geometry | null | undefined, props: Record<string, unknown>): FeatureCollection | undefined {
  if (!g) return undefined;
  return { type: "FeatureCollection", features: [{ type: "Feature", properties: props, geometry: g } as Feature] };
}

export default function Validate() {
  const { slug = "" } = useParams();
  const { t, lang } = useLang();
  const { lite } = useLite();
  const ev = useEvent(slug);
  const val = useValidation(slug);
  const ours = useLayer(slug, "flood", true);
  const agent = useAgentEvents(slug);
  const skip = agent.data?.filter((e) => e.step === "validate" && e.message?.startsWith("skipped")).slice(-1)[0]?.message?.replace(/^skipped:\s*/, "");
  const [pos, setPos] = useState(50);
  const [mapA, setMapA] = useState<MlMap | null>(null);
  const [mapB, setMapB] = useState<MlMap | null>(null);
  const syncing = useRef(false);
  const [fly, setFly] = useState<{ lon: number; lat: number; zoom?: number; key: number } | null>(null);

  useEffect(() => {
    if (!mapA || !mapB) return;
    const sync = () => {
      if (syncing.current) return;
      syncing.current = true;
      mapB.jumpTo({ center: mapA.getCenter(), zoom: mapA.getZoom(), bearing: mapA.getBearing(), pitch: mapA.getPitch() });
      syncing.current = false;
    };
    mapA.on("move", sync);
    sync();
    return () => { mapA.off("move", sync); };
  }, [mapA, mapB]);

  const v = val.data;
  const refFc = useMemo(() => toFc(v?.reference_geom, { confidence: "high" }), [v]);
  const bb = ev.data?.bbox as Bbox | undefined;
  const showFailure = () => {
    if (!v?.failure_geom) return;
    const c = center({ type: "Feature", properties: {}, geometry: v.failure_geom }).geometry.coordinates;
    setFly({ lon: c[0], lat: c[1], zoom: 13, key: Date.now() });
  };
  const gapText = (n: number | null | undefined) => n == null ? "" : n === 0 ? t("validate.gap_same") : n > 0
    ? `${t("validate.optical_taken")} ${n} ${t("validate.gap_after")}` : `${t("validate.optical_taken")} ${-n} ${t("validate.gap_before")}`;
  const metric = (label: string, n: number | undefined) => (
    <div className="plate p-3"><div className="text-[11px] uppercase text-mute">{label}</div><div className="num text-4xl">{n == null ? "-" : n.toFixed(2)}</div></div>
  );

  return (
    <div className="h-full flex flex-col">
      <header className="shrink-0 bg-navy border-b border-hair flex flex-wrap items-center gap-3 px-3 py-2">
        <Link to={`/e/${slug}?lang=${lang}`} className="btn"><ArrowLeft size={16} aria-hidden />{t("sitrep.back")}</Link>
        <Brand /><h1 className="font-display text-2xl flex-1">{t("validate.title")}</h1><LangToggle />
      </header>
      {val.isLoading && <div className="p-4"><Skeleton className="h-40" /></div>}
      {val.error && <div className="p-4"><ErrorBox error={val.error} onRetry={() => val.refetch()} /></div>}
      {v && !v.available && <div className="p-4"><EmptyBox>{t("validate.empty")}{skip && lang === "en" && <span className="block mt-2 text-sm text-mute">{t("validate.skipped")}{skip}</span>}</EmptyBox></div>}
      {v?.available && bb && (
        <div className="flex-1 min-h-0 md:flex">
          <aside className="md:w-[320px] shrink-0 bg-navy border-r border-hair p-3 space-y-3 overflow-auto">
            <div><div className="text-xs uppercase text-mute">{t("validate.reference")}</div><div className="font-semibold">{v.reference_name}</div>{v.reference_date && <div className="text-sm text-mute font-mono">{v.reference_date}</div>}</div>
            <div className="grid grid-cols-2 gap-2">{metric(t("validate.iou"), v.iou)}{metric(t("validate.f1"), v.f1)}{metric(t("validate.precision"), v.precision)}{metric(t("validate.recall"), v.recall)}</div>
            <div className="flex items-center gap-2"><SourceChip id={v.query_id} /></div>
            {v.failure_note && (
              <div className="plate p-3" data-tone="amber"><div className="text-xs uppercase text-amber font-semibold">{t("validate.failure")}</div><p className="text-sm mt-1">{lang === "en" || !v.failure_code ? v.failure_note : <>{gapText(v.gap_days)} {t(`validate.cause.${v.failure_code}` as Key)}</>}</p>
                {v.failure_geom && <button className="btn mt-2" onClick={showFailure}><Crosshair size={16} aria-hidden />{t("validate.show_failure")}</button>}</div>
            )}
          </aside>
          <div className="relative flex-1 min-h-[420px]">
            <MapView mode="plain" bbox={bb} lang={lang} lite={lite} terrain3d={false} satellite visible={OFF} data={{ flood: ours.data }} flyTo={fly} onMap={setMapA} />
            <div className="absolute inset-0 pointer-events-none" style={{ clipPath: `inset(0 0 0 ${pos}%)` }}>
              <MapView mode="plain" bbox={bb} lang={lang} lite={lite} terrain3d={false} satellite visible={OFF} data={{ flood: refFc }} onMap={setMapB} />
            </div>
            <div className="absolute top-0 bottom-0 w-0.5 bg-tealhi pointer-events-none z-10" style={{ left: `${pos}%` }} aria-hidden />
            <span className="absolute top-2 left-2 bg-navy border border-hair px-2 py-1 text-xs font-semibold z-10">{t("validate.ours")}</span>
            <span className="absolute top-2 right-12 bg-navy border border-hair px-2 py-1 text-xs font-semibold z-10">{t("validate.ref")}</span>
            <input type="range" min={0} max={100} value={pos} onChange={(e) => setPos(Number(e.target.value))} aria-label={`${t("validate.ours")} / ${t("validate.ref")}`}
              className="absolute bottom-6 left-1/2 -translate-x-1/2 w-[min(420px,80%)] z-20 accent-[#37C2CC] h-11" />
          </div>
        </div>
      )}
    </div>
  );
}