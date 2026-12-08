import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

export function useReducedMotion(): boolean {
  const [r, setR] = useState(() => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false);
  useEffect(() => {
    const m = window.matchMedia("(prefers-reduced-motion: reduce)");
    const h = () => setR(m.matches);
    m.addEventListener("change", h);
    return () => m.removeEventListener("change", h);
  }, []);
  return r;
}

export function hasWebGL(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch { return false; }
}

function autoLite(): boolean {
  const nav = navigator as Navigator & { connection?: { saveData?: boolean }; deviceMemory?: number };
  return (navigator.hardwareConcurrency ?? 8) <= 4 || nav.connection?.saveData === true || (nav.deviceMemory ?? 8) <= 2;
}

/** Lite mode: 2D, no continuous animations. Auto-detected, overridable with ?lite=0|1. */
export function useLite(): { lite: boolean; setLite: (v: boolean) => void } {
  const [params, setParams] = useSearchParams();
  const q = params.get("lite");
  const reduced = useReducedMotion();
  const lite = q === "1" ? true : q === "0" ? false : autoLite() || reduced;
  const setLite = (v: boolean) => { const n = new URLSearchParams(params); n.set("lite", v ? "1" : "0"); setParams(n, { replace: true }); };
  return { lite, setLite };
}
export function useMedia(query: string): boolean {
  const [m, setM] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const h = () => setM(mq.matches);
    mq.addEventListener("change", h);
    return () => mq.removeEventListener("change", h);
  }, [query]);
  return m;
}