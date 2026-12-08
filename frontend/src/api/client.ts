import type { Fc, ApiLayer } from "./types";

export const API = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "http://localhost:8000";
export const LIVE_ENABLED = import.meta.env.VITE_ENABLE_LIVE === "true";

export class ApiFailure extends Error {
  constructor(public code: string, message: string, public action: string, public status: number) { super(message); }
}

type Listener = (waking: boolean) => void;
const listeners = new Set<Listener>();
let pending = 0;
let waking = false;
export function onWaking(l: Listener): () => void { listeners.add(l); l(waking); return () => { listeners.delete(l); }; }
function setWaking(v: boolean) { if (v !== waking) { waking = v; listeners.forEach((l) => l(v)); } }

async function raw(path: string, init?: RequestInit, retries = 2): Promise<Response> {
  pending++;
  const timer = window.setTimeout(() => setWaking(true), 4000);
  try {
    for (let attempt = 0; ; attempt++) {
      try {
        const res = await fetch(`${API}${path}`, init);
        if (res.status === 502 || res.status === 503 || res.status === 504) throw new Error(`gateway ${res.status}`);
        return res;
      } catch (e) {
        if (attempt >= retries) throw e;
        await new Promise((r) => setTimeout(r, 3000 * (attempt + 1)));
      }
    }
  } finally {
    window.clearTimeout(timer);
    if (--pending === 0) setWaking(false);
  }
}

async function parse<T>(res: Response): Promise<T> {
  if (res.ok) return (await res.json()) as T;
  let body: any = null;
  try { body = await res.json(); } catch { /* not json */ }
  const e = body?.error;
  throw new ApiFailure(e?.code ?? "HTTP_ERROR", e?.message ?? `Request failed (${res.status})`, e?.action ?? "Retry in a moment.", res.status);
}

export async function get<T>(path: string): Promise<T> {
  try { return await parse<T>(await raw(path)); }
  catch (e) { if (e instanceof ApiFailure) throw e; throw new ApiFailure("NETWORK", "The server did not respond.", "Check your connection and retry.", 0); }
}

export async function post<T>(path: string, body: unknown, headers: Record<string, string> = {}): Promise<T> {
  try { return await parse<T>(await raw(path, { method: "POST", headers: { "Content-Type": "application/json", ...headers }, body: JSON.stringify(body) })); }
  catch (e) { if (e instanceof ApiFailure) throw e; throw new ApiFailure("NETWORK", "The server did not respond.", "Check your connection and retry.", 0); }
}

export async function postBlob(path: string, body: unknown): Promise<Blob> {
  const res = await raw(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) throw new ApiFailure("PDF_FAILED", "The PDF could not be created.", "Retry, or use the preview.", res.status);
  return res.blob();
}

export const layerUrl = (slug: string, layer: ApiLayer) => `/events/${slug}/layers/${layer}`;
export const getLayer = (slug: string, layer: ApiLayer) => get<Fc>(layerUrl(slug, layer));