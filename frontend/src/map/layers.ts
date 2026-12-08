import type { ExpressionSpecification, GeoJSONSource, Map } from "maplibre-gl";
import type { FeatureCollection } from "geojson";
import { EMPTY, hatchImage } from "./geo";
import { FONT_BOLD, labelField } from "./style";
import type { Lang } from "../i18n";

export const SOURCES = ["flood", "roads", "bridges", "bridge-cols", "bridge-pts", "settlements", "hospitals", "buildings", "debris", "reach", "route", "breakpt", "sel", "draw"] as const;
export type SourceId = (typeof SOURCES)[number];

export const LAYER_GROUPS: Record<string, string[]> = {
  flood: ["flood-b", "flood-a", "flood-low", "flood-edge"],
  roads: ["roads-base", "roads-flooded"],
  bridges: ["bridges-casing", "bridges-line", "bridge-cols", "bridge-labels", "bridge-pulse"],
  buildings: ["buildings"],
  settlements: ["settle-ripple", "settlements", "settle-labels"],
  hospitals: ["hospitals", "hospitals-cross"],
  debris: ["debris-fill", "debris-edge"],
  reach: ["reach-fill", "reach-edge"],
};

const STATUS_COLOR: ExpressionSpecification = ["match", ["get", "status"], "likely_impacted", "#E5483A", "confirmed_destroyed", "#E5483A", "#F28C28"];

export function setupLayers(map: Map, lang: Lang): void {
  if (!map.hasImage("hatch")) map.addImage("hatch", hatchImage(), { pixelRatio: 2 });
  for (const id of SOURCES) if (!map.getSource(id)) map.addSource(id, { type: "geojson", data: EMPTY });
  const add = (l: Parameters<Map["addLayer"]>[0]) => { if (!map.getLayer(l.id)) map.addLayer(l); };

  const REACH: ExpressionSpecification = ["match", ["get", "minutes"], 15, "#2FB5A3", 30, "#8CC152", 60, "#E8C547", 120, "#E8883A", "#C0504D"];
  add({ id: "reach-fill", type: "fill", source: "reach", paint: { "fill-color": REACH, "fill-opacity": 0.22 } });
  add({ id: "reach-edge", type: "line", source: "reach", paint: { "line-color": REACH, "line-width": 1.2, "line-opacity": 0.8 } });
  add({ id: "flood-b", type: "fill", source: "flood", filter: ["!=", ["get", "confidence"], "low"], paint: { "fill-color": "#5B93F0", "fill-opacity": 0.3 } });
  add({ id: "flood-a", type: "fill", source: "flood", filter: ["!=", ["get", "confidence"], "low"], paint: { "fill-color": "#2F6FDE", "fill-opacity": 0.45 } });
  add({ id: "flood-low", type: "fill", source: "flood", filter: ["==", ["get", "confidence"], "low"], paint: { "fill-pattern": "hatch", "fill-opacity": 0.85 } });
  add({ id: "flood-edge", type: "line", source: "flood", paint: { "line-color": "#7FB0FF", "line-width": 1.2, "line-opacity": 0.9 } });

  add({ id: "debris-fill", type: "fill", source: "debris", paint: { "fill-color": "#D9822B", "fill-opacity": ["match", ["get", "confidence"], "medium", 0.5, 0.28] } });
  add({ id: "debris-edge", type: "line", source: "debris", paint: { "line-color": "#F2A65A", "line-width": 1.2, "line-dasharray": [2, 1.5] } });

  const roadW = (a: number, b: number): ExpressionSpecification => ["match", ["get", "road_class"], ["motorway", "trunk", "primary"], a, ["secondary", "tertiary"], b, b * 0.6];
  add({ id: "roads-base", type: "line", source: "roads", filter: ["!=", ["get", "flooded"], true],
    paint: { "line-color": "#4F7B99", "line-width": ["interpolate", ["linear"], ["zoom"], 9, roadW(1.2, 0.8), 15, roadW(3.5, 2.4)] } });
  add({ id: "roads-flooded", type: "line", source: "roads", filter: ["==", ["get", "flooded"], true],
    paint: { "line-color": "#E5483A", "line-width": ["interpolate", ["linear"], ["zoom"], 9, 2, 15, 5] } });

  add({ id: "buildings", type: "fill-extrusion", source: "buildings", minzoom: 13,
    paint: { "fill-extrusion-color": ["case", ["==", ["get", "affected"], true], "#E5483A", "#1F4361"], "fill-extrusion-height": 6, "fill-extrusion-opacity": 0.88 } });

  add({ id: "bridges-casing", type: "line", source: "bridges", paint: { "line-color": "#07131F", "line-width": 7 } });
  add({ id: "bridges-line", type: "line", source: "bridges", paint: { "line-color": STATUS_COLOR, "line-width": 4 } });
  add({ id: "bridge-cols", type: "fill-extrusion", source: "bridge-cols",
    paint: { "fill-extrusion-color": STATUS_COLOR, "fill-extrusion-height": ["get", "h"], "fill-extrusion-base": 0, "fill-extrusion-opacity": 0.92 } });
  add({ id: "bridge-pulse", type: "circle", source: "bridge-pts", filter: ["==", ["get", "status"], "likely_impacted"],
    paint: { "circle-radius": 10, "circle-color": "rgba(229,72,58,0)", "circle-stroke-color": "#E5483A", "circle-stroke-width": 2, "circle-stroke-opacity": 0.8, "circle-pitch-alignment": "map" } });
  add({ id: "bridge-labels", type: "symbol", source: "bridge-pts", filter: ["<=", ["get", "rank"], 3],
    layout: { "text-field": ["to-string", ["get", "rank"]], "text-font": FONT_BOLD, "text-size": 15, "text-allow-overlap": true, "text-offset": [0, -1.2] },
    paint: { "text-color": "#FFFFFF", "text-halo-color": "#07131F", "text-halo-width": 2 } });

  const sColor: ExpressionSpecification = ["match", ["get", "status"], "unreachable", "#E5483A", "delayed", "#F28C28", "no_road_data", "#8FA6B8", "#37C2CC"];
  add({ id: "settle-ripple", type: "circle", source: "settlements", filter: ["==", ["get", "status"], "unreachable"],
    paint: { "circle-radius": 8, "circle-color": "rgba(229,72,58,0)", "circle-stroke-color": "#E5483A", "circle-stroke-width": 2, "circle-stroke-opacity": 0.7 } });
  add({ id: "settlements", type: "circle", source: "settlements",
    paint: { "circle-radius": ["case", ["==", ["get", "status"], "ok"], 3, 6], "circle-color": sColor, "circle-stroke-color": "#07131F", "circle-stroke-width": 1.5 } });
  add({ id: "settle-labels", type: "symbol", source: "settlements", minzoom: 11, filter: ["!=", ["get", "status"], "ok"],
    layout: { "text-field": labelField(lang), "text-font": FONT_BOLD, "text-size": 12, "text-offset": [0, 1.1], "text-anchor": "top", "text-optional": true },
    paint: { "text-color": "#EAF2F5", "text-halo-color": "#07131F", "text-halo-width": 1.6 } });

  add({ id: "hospitals", type: "circle", source: "hospitals", paint: { "circle-radius": 9, "circle-color": "#EAF2F5", "circle-stroke-color": "#0E7C86", "circle-stroke-width": 2 } });
  add({ id: "hospitals-cross", type: "symbol", source: "hospitals",
    layout: { "text-field": "+", "text-font": FONT_BOLD, "text-size": 18, "text-allow-overlap": true }, paint: { "text-color": "#C0392B" } });

  add({ id: "route-casing", type: "line", source: "route", paint: { "line-color": "#07131F", "line-width": 7 } });
  add({ id: "route-line", type: "line", source: "route", paint: { "line-color": "#37C2CC", "line-width": 3.5, "line-dasharray": [0, 4, 3] } });
  add({ id: "break-pulse", type: "circle", source: "breakpt", paint: { "circle-radius": 12, "circle-color": "rgba(229,72,58,0)", "circle-stroke-color": "#E5483A", "circle-stroke-width": 2 } });
  add({ id: "break-dot", type: "circle", source: "breakpt", paint: { "circle-radius": 7, "circle-color": "#E5483A", "circle-stroke-color": "#FFFFFF", "circle-stroke-width": 2 } });
  add({ id: "break-x", type: "symbol", source: "breakpt", layout: { "text-field": "×", "text-font": FONT_BOLD, "text-size": 16, "text-allow-overlap": true }, paint: { "text-color": "#FFFFFF" } });
  add({ id: "sel-ring", type: "circle", source: "sel", paint: { "circle-radius": 16, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#EAF2F5", "circle-stroke-width": 2.5 } });
  add({ id: "draw-fill", type: "fill", source: "draw", paint: { "fill-color": "#37C2CC", "fill-opacity": 0.15 } });
  add({ id: "draw-line", type: "line", source: "draw", paint: { "line-color": "#37C2CC", "line-width": 2, "line-dasharray": [2, 2] } });
}

export function setData(map: Map, id: SourceId, fc: FeatureCollection): void {
  (map.getSource(id) as GeoJSONSource | undefined)?.setData(fc);
}

export function setGroupVisible(map: Map, group: keyof typeof LAYER_GROUPS, visible: boolean): void {
  for (const id of LAYER_GROUPS[group]) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", visible ? "visible" : "none");
}