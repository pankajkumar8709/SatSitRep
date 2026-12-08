import maplibregl, { type Map as MlMap } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import type { FeatureCollection, Geometry } from "geojson";
import type { BridgeItem, LayerName } from "../api/types";
import type { Lang } from "../i18n";
import { animState, applyStatic, runReveal, startAnim } from "./anim";
import { EMPTY, bridgeColumns, breakPoint, floodWithKeys, pointFeature } from "./geo";
import { LAYER_GROUPS, setData, setGroupVisible, setupLayers } from "./layers";
import { EXAGGERATION, baseStyle, labelField } from "./style";

export type Pick = { kind: "settlement" | "bridge" | "hospital"; props: Record<string, any>; lon: number; lat: number };
export type Bbox = [number, number, number, number];

interface Props {
  mode: "hero" | "workspace" | "plain";
  bbox: Bbox;
  lang: Lang;
  lite: boolean;
  terrain3d: boolean;
  satellite: boolean;
  visible: Record<LayerName, boolean>;
  data: Partial<Record<LayerName, FeatureCollection>>;
  route?: Geometry | null;
  selection?: { lon: number; lat: number } | null;
  flyTo?: { lon: number; lat: number; zoom?: number; key: number } | null;
  revealKey?: number;
  drawMode?: boolean;
  extraFc?: { id: "flood" | "draw"; fc: FeatureCollection } | null;
  onPick?: (p: Pick) => void;
  onScanX?: (x: number | null) => void;
  onDrawn?: (b: Bbox) => void;
  onMap?: (m: MlMap) => void;
  onFail?: () => void;
}

const PITCH = 55;

export function MapView(p: Props) {
  const box = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MlMap | null>(null);
  const [ready, setReady] = useState(false);
  const cb = useRef(p);
  cb.current = p;
  const floodExtent = useRef<{ minX: number; maxX: number }>({ minX: 0, maxX: 0 });
  const stopAnim = useRef<(() => void) | null>(null);

  // create map once
  useEffect(() => {
    if (!box.current) return;
    let map: MlMap;
    try {
      map = new maplibregl.Map({
        container: box.current, style: baseStyle(p.lang), bounds: p.bbox, fitBoundsOptions: { padding: 40, pitch: p.terrain3d ? PITCH : 0, bearing: p.terrain3d ? -12 : 0 },
        interactive: p.mode !== "hero", attributionControl: { compact: true }, maxPitch: 78, pitch: p.terrain3d ? PITCH : 0,
        antialias: true,
      } as maplibregl.MapOptions);
    } catch {
      cb.current.onFail?.();
      return;
    }
    mapRef.current = map;
    if (p.mode !== "hero") map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "bottom-right");
    map.on("load", () => {
      setupLayers(map, cb.current.lang);
      setReady(true);
      cb.current.onMap?.(map);
    });
    map.on("error", (e) => { if (!map.isStyleLoaded() && !(e as any).sourceId) cb.current.onFail?.(); });
    return () => { stopAnim.current?.(); map.remove(); mapRef.current = null; setReady(false); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const map = ready ? mapRef.current : null;

  // camera follows bbox (event switch)
  const bboxKey = p.bbox.join(",");
  useEffect(() => {
    if (!map) return;
    map.fitBounds(p.bbox, { padding: 40, pitch: p.terrain3d ? PITCH : 0, bearing: p.terrain3d ? -12 : 0, duration: p.lite ? 0 : 1600 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, bboxKey]);

  // terrain on/off
  useEffect(() => {
    if (!map) return;
    map.setTerrain(p.terrain3d ? { source: "dem", exaggeration: EXAGGERATION } : null);
    map.easeTo({ pitch: p.terrain3d ? PITCH : 0, bearing: p.terrain3d ? -12 : 0, duration: p.lite ? 0 : 900 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, p.terrain3d]);

  // basemap
  useEffect(() => {
    if (!map) return;
    map.setLayoutProperty("sat", "visibility", p.satellite ? "visible" : "none");
    map.setPaintProperty("landcover", "fill-opacity", p.satellite ? 0 : 0.55);
    map.setPaintProperty("water", "fill-opacity", p.satellite ? 0 : 1);
    map.setPaintProperty("hillshade", "hillshade-exaggeration", p.satellite ? 0.25 : 0.5);
  }, [map, p.satellite]);

  // language
  useEffect(() => {
    if (!map) return;
    for (const id of ["place-labels", "settle-labels"]) if (map.getLayer(id)) map.setLayoutProperty(id, "text-field", labelField(p.lang));
  }, [map, p.lang]);

  // layer visibility
  useEffect(() => {
    if (!map) return;
    for (const g of Object.keys(LAYER_GROUPS)) setGroupVisible(map, g, p.visible[g as LayerName] ?? true);
  }, [map, p.visible]);

  // data
  useEffect(() => {
    if (!map) return;
    const d = p.data;
    if (d.flood) { const f = floodWithKeys(d.flood); floodExtent.current = { minX: f.minX, maxX: f.maxX }; setData(map, "flood", f.fc); }
    if (d.roads) setData(map, "roads", d.roads);
    if (d.buildings) setData(map, "buildings", d.buildings);
    if (d.settlements) setData(map, "settlements", d.settlements);
    if (d.hospitals) setData(map, "hospitals", d.hospitals);
    if (d.debris) setData(map, "debris", d.debris);
    setData(map, "reach", d.reach ?? EMPTY);
    if (d.bridges) {
      setData(map, "bridges", d.bridges);
      const items: BridgeItem[] = d.bridges.features.map((f) => {
        const q = f.properties as any;
        return { bridge_id: q.bridge_id, rank: q.rank, name: q.name ?? "", bridge_status: q.status, people_isolated: q.people_isolated, settlements_isolated: q.settlements_isolated, people_restorable: q.people_restorable, lon: q.lon, lat: q.lat };
      });
      const { cols, pts } = bridgeColumns(items);
      setData(map, "bridge-cols", cols);
      setData(map, "bridge-pts", pts);
    }
  }, [map, p.data]);

  // route and break marker
  const brk = useMemo(() => breakPoint(p.route ?? null, p.data.roads), [p.route, p.data.roads]);
  useEffect(() => {
    if (!map) return;
    setData(map, "route", p.route ? { type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry: p.route }] } : EMPTY);
    setData(map, "breakpt", brk ? pointFeature(brk[0], brk[1]) : EMPTY);
  }, [map, p.route, brk]);

  // selection ring
  useEffect(() => {
    if (!map) return;
    setData(map, "sel", p.selection ? pointFeature(p.selection.lon, p.selection.lat) : EMPTY);
  }, [map, p.selection]);

  // fly to
  const fk = p.flyTo?.key;
  useEffect(() => {
    if (!map || !p.flyTo) return;
    map.flyTo({ center: [p.flyTo.lon, p.flyTo.lat], zoom: p.flyTo.zoom ?? 13.5, pitch: p.terrain3d ? 60 : 0, duration: p.lite ? 0 : 1200, essential: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, fk]);

  // continuous animation (off in lite mode)
  useEffect(() => {
    if (!map || p.mode === "hero") return;
    stopAnim.current?.();
    stopAnim.current = null;
    if (p.lite) applyStatic(map); else stopAnim.current = startAnim(map);
    return () => { stopAnim.current?.(); stopAnim.current = null; };
  }, [map, p.lite, p.mode]);

  // scan reveal
  const rk = p.revealKey;
  useEffect(() => {
    if (!map || !rk || p.lite) return;
    const { minX, maxX } = floodExtent.current;
    if (!(maxX > minX)) return;
    return runReveal(map, minX, maxX, 900, (x) => cb.current.onScanX?.(x));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, rk]);
  useEffect(() => () => { animState.reveal = false; }, []);

  // hero: slow orbit
  useEffect(() => {
    if (!map || p.mode !== "hero" || p.lite) return;
    let raf = 0, last = 0;
    const base = -12;
    const loop = (t: number) => {
      raf = requestAnimationFrame(loop);
      if (document.hidden || t - last < 33) return;
      last = t;
      map.setBearing(base + Math.sin(t / 14000) * 28);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [map, p.mode, p.lite]);

  // clicks
  useEffect(() => {
    if (!map || p.mode !== "workspace") return;
    const handlers: Array<[string, "settlement" | "bridge" | "hospital"]> = [["settlements", "settlement"], ["bridge-cols", "bridge"], ["bridges-line", "bridge"], ["hospitals", "hospital"]];
    const fns = handlers.map(([layer, kind]) => {
      const fn = (e: maplibregl.MapLayerMouseEvent) => {
        const f = e.features?.[0];
        if (!f) return;
        cb.current.onPick?.({ kind, props: f.properties ?? {}, lon: e.lngLat.lng, lat: e.lngLat.lat });
      };
      const enter = () => { map.getCanvas().style.cursor = "pointer"; };
      const leave = () => { map.getCanvas().style.cursor = ""; };
      map.on("click", layer, fn); map.on("mouseenter", layer, enter); map.on("mouseleave", layer, leave);
      return () => { map.off("click", layer, fn); map.off("mouseenter", layer, enter); map.off("mouseleave", layer, leave); };
    });
    return () => fns.forEach((f) => f());
  }, [map, p.mode]);

  // draw a box (live runs)
  useEffect(() => {
    if (!map || !p.drawMode) return;
    map.dragPan.disable();
    map.getCanvas().style.cursor = "crosshair";
    let start: maplibregl.LngLat | null = null;
    const rect = (a: maplibregl.LngLat, b: maplibregl.LngLat): FeatureCollection => ({
      type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[[a.lng, a.lat], [b.lng, a.lat], [b.lng, b.lat], [a.lng, b.lat], [a.lng, a.lat]]] } }],
    });
    const down = (e: maplibregl.MapMouseEvent | maplibregl.MapTouchEvent) => { start = e.lngLat; };
    const move = (e: maplibregl.MapMouseEvent | maplibregl.MapTouchEvent) => { if (start) setData(map, "draw", rect(start, e.lngLat)); };
    const up = (e: maplibregl.MapMouseEvent | maplibregl.MapTouchEvent) => {
      if (!start) return;
      const a = start, b = e.lngLat;
      start = null;
      cb.current.onDrawn?.([Math.min(a.lng, b.lng), Math.min(a.lat, b.lat), Math.max(a.lng, b.lng), Math.max(a.lat, b.lat)]);
    };
    map.on("mousedown", down); map.on("touchstart", down); map.on("mousemove", move); map.on("touchmove", move); map.on("mouseup", up); map.on("touchend", up);
    return () => {
      map.off("mousedown", down); map.off("touchstart", down); map.off("mousemove", move); map.off("touchmove", move); map.off("mouseup", up); map.off("touchend", up);
      map.dragPan.enable(); map.getCanvas().style.cursor = ""; setData(map, "draw", EMPTY);
    };
  }, [map, p.drawMode]);

  // extra data (validation reference)
  useEffect(() => {
    if (!map || !p.extraFc) return;
    setData(map, p.extraFc.id, p.extraFc.fc);
  }, [map, p.extraFc]);

  return <div ref={box} className="absolute inset-0" role="application" aria-label="Map" />;
}
