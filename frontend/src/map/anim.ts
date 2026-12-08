import type { Map } from "maplibre-gl";

export const animState = { reveal: false };

const DASH: number[][] = [[0, 4, 3], [0.5, 4, 2.5], [1, 4, 2], [1.5, 4, 1.5], [2, 4, 1], [2.5, 4, 0.5], [3, 4, 0],
  [0, 0.5, 3, 3.5], [0, 1, 3, 3], [0, 1.5, 3, 2.5], [0, 2, 3, 2], [0, 2.5, 3, 1.5], [0, 3, 3, 1], [0, 3.5, 3, 0.5]];

const has = (m: Map, id: string) => !!m.getLayer(id);

/** Static values used in lite and reduced-motion mode. */
export function applyStatic(map: Map): void {
  if (has(map, "flood-a") && !animState.reveal) { map.setPaintProperty("flood-a", "fill-opacity", 0.5); map.setPaintProperty("flood-b", "fill-opacity", 0.3); }
  if (has(map, "route-line")) map.setPaintProperty("route-line", "line-dasharray", [3, 2]);
}

/** Water shimmer, marching route dashes, pulses. Returns a stop function. One rAF loop, throttled to about 20 fps. */
export function startAnim(map: Map): () => void {
  let raf = 0;
  let last = 0;
  let stopped = false;
  const loop = (t: number) => {
    if (stopped) return;
    raf = requestAnimationFrame(loop);
    if (document.hidden || t - last < 50) return;
    last = t;
    if (!animState.reveal && has(map, "flood-a")) {
      const s = Math.sin((2 * Math.PI * t) / 2400);
      map.setPaintProperty("flood-a", "fill-opacity", 0.46 + 0.12 * s);
      map.setPaintProperty("flood-b", "fill-opacity", 0.3 - 0.1 * s);
    }
    if (has(map, "route-line")) map.setPaintProperty("route-line", "line-dasharray", DASH[Math.floor(t / 90) % DASH.length]);
    const p = (t % 2000) / 2000;
    if (has(map, "settle-ripple")) { map.setPaintProperty("settle-ripple", "circle-radius", 6 + 22 * p); map.setPaintProperty("settle-ripple", "circle-stroke-opacity", 0.8 * (1 - p)); }
    const q = (t % 1000) / 1000;
    if (has(map, "bridge-pulse")) { map.setPaintProperty("bridge-pulse", "circle-radius", 8 + 16 * q); map.setPaintProperty("bridge-pulse", "circle-stroke-opacity", 0.9 * (1 - q)); }
    if (has(map, "break-pulse")) { map.setPaintProperty("break-pulse", "circle-radius", 8 + 14 * q); map.setPaintProperty("break-pulse", "circle-stroke-opacity", 1 - q); }
  };
  raf = requestAnimationFrame(loop);
  return () => { stopped = true; cancelAnimationFrame(raf); };
}

/** Scan-line reveal: polygons switch on as a line sweeps west to east. onX receives the line position in pixels, null at the end. */
export function runReveal(map: Map, minX: number, maxX: number, ms: number, onX: (x: number | null) => void): () => void {
  animState.reveal = true;
  const start = performance.now();
  let raf = 0;
  let cancelled = false;
  const lat = map.getCenter().lat;
  const expr = (th: number) => ["case", ["<=", ["get", "cx"], th], 0.5, 0] as unknown as number;
  const step = (now: number) => {
    if (cancelled) return;
    const k = Math.min(1, (now - start) / ms);
    const lon = minX + (maxX - minX) * k;
    if (has(map, "flood-a")) { map.setPaintProperty("flood-a", "fill-opacity", expr(lon)); map.setPaintProperty("flood-b", "fill-opacity", ["case", ["<=", ["get", "cx"], lon], 0.3, 0] as unknown as number); }
    onX(map.project([lon, lat]).x);
    if (k < 1) raf = requestAnimationFrame(step);
    else { animState.reveal = false; onX(null); applyStatic(map); }
  };
  raf = requestAnimationFrame(step);
  return () => { cancelled = true; cancelAnimationFrame(raf); animState.reveal = false; onX(null); };
}