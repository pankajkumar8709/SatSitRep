import { bbox as turfBbox, flatten } from "@turf/turf";
import type { Feature, FeatureCollection, Geometry, Point, Polygon } from "geojson";
import type { BridgeItem } from "../api/types";

export const EMPTY: FeatureCollection = { type: "FeatureCollection", features: [] };

/** Square footprint (about 35 m) around a point, for native fill-extrusion columns that follow the terrain. */
function square(lon: number, lat: number, halfMetres = 18): Polygon {
  const dLat = halfMetres / 110574;
  const dLon = halfMetres / (111320 * Math.cos((lat * Math.PI) / 180));
  return { type: "Polygon", coordinates: [[[lon - dLon, lat - dLat], [lon + dLon, lat - dLat], [lon + dLon, lat + dLat], [lon - dLon, lat + dLat], [lon - dLon, lat - dLat]]] };
}

/** Column height: relative scale, 60 m minimum, 900 m for the largest value. */
export function bridgeColumns(items: BridgeItem[]): { cols: FeatureCollection; pts: FeatureCollection } {
  const max = Math.max(1, ...items.map((b) => b.people_isolated));
  const cols: Feature[] = [];
  const pts: Feature[] = [];
  for (const b of items) {
    const h = 60 + 840 * Math.sqrt(b.people_isolated / max);
    const props = { bridge_id: b.bridge_id, rank: b.rank, status: b.bridge_status, h, people_isolated: b.people_isolated, name: b.name };
    cols.push({ type: "Feature", properties: props, geometry: square(b.lon, b.lat) });
    pts.push({ type: "Feature", properties: props, geometry: { type: "Point", coordinates: [b.lon, b.lat] } as Point });
  }
  return { cols: { type: "FeatureCollection", features: cols }, pts: { type: "FeatureCollection", features: pts } };
}

/** Split flood multipolygons into single polygons carrying the west edge longitude, used by the scan reveal. */
export function floodWithKeys(fc: FeatureCollection): { fc: FeatureCollection; minX: number; maxX: number } {
  const out: Feature[] = [];
  let minX = Infinity, maxX = -Infinity;
  for (const f of fc.features) {
    const parts = flatten(f as Feature<Geometry>) as FeatureCollection;
    for (const p of parts.features) {
      const [x0, , x1] = turfBbox(p);
      minX = Math.min(minX, x0); maxX = Math.max(maxX, x1);
      out.push({ type: "Feature", properties: { ...(f.properties ?? {}), cx: x0 }, geometry: p.geometry });
    }
  }
  return { fc: { type: "FeatureCollection", features: out }, minX, maxX };
}

export function pointFeature(lon: number, lat: number, props: Record<string, unknown> = {}): FeatureCollection {
  return { type: "FeatureCollection", features: [{ type: "Feature", properties: props, geometry: { type: "Point", coordinates: [lon, lat] } }] };
}

/** First flooded road piece that the route touches, as a point. Marks where the route breaks. */
export function breakPoint(route: Geometry | null, roads: FeatureCollection | undefined): [number, number] | null {
  if (!route || !roads) return null;
  const rb = turfBbox({ type: "Feature", properties: {}, geometry: route });
  for (const f of roads.features) {
    if (!f.properties?.flooded) continue;
    const g = f.geometry;
    if (g.type !== "LineString") continue;
    const mid = g.coordinates[Math.floor(g.coordinates.length / 2)];
    if (mid[0] < rb[0] - 1e-4 || mid[0] > rb[2] + 1e-4 || mid[1] < rb[1] - 1e-4 || mid[1] > rb[3] + 1e-4) continue;
    const parts = route.type === "MultiLineString" ? route.coordinates : route.type === "LineString" ? [route.coordinates] : [];
    for (const line of parts) for (const c of line) {
      if (Math.abs(c[0] - mid[0]) < 6e-4 && Math.abs(c[1] - mid[1]) < 6e-4) return [mid[0], mid[1]];
    }
  }
  return null;
}

export function hatchImage(): ImageData {
  const s = 16;
  const c = document.createElement("canvas");
  c.width = c.height = s;
  const g = c.getContext("2d")!;
  g.strokeStyle = "#7FB0FF";
  g.lineWidth = 2;
  g.beginPath(); g.moveTo(-2, s + 2); g.lineTo(s + 2, -2); g.moveTo(-2, 2 * s + 2); g.lineTo(2 * s + 2, -2); g.stroke();
  return g.getImageData(0, 0, s, s);
}