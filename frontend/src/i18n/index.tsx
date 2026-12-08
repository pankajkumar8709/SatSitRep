import { createContext, useCallback, useContext, useEffect, useMemo, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import en from "./en.json";
import hi from "./hi.json";

export type Lang = "en" | "hi";
export type Key = keyof typeof en;
const dicts: Record<Lang, Record<string, string>> = { en, hi };

interface Ctx { lang: Lang; setLang: (l: Lang) => void; t: (k: Key) => string }
const LangCtx = createContext<Ctx>({ lang: "en", setLang: () => undefined, t: (k) => en[k] });

function initial(params: URLSearchParams): Lang {
  const q = params.get("lang");
  if (q === "hi" || q === "en") return q;
  try { const s = localStorage.getItem("lang"); if (s === "hi" || s === "en") return s; } catch { /* storage blocked */ }
  return "en";
}

export function LangProvider({ children }: { children: ReactNode }) {
  const [params, setParams] = useSearchParams();
  const lang = initial(params);
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  const setLang = useCallback((l: Lang) => {
    try { localStorage.setItem("lang", l); } catch { /* storage blocked */ }
    const next = new URLSearchParams(params);
    next.set("lang", l);
    setParams(next, { replace: true });
  }, [params, setParams]);
  const t = useCallback((k: Key) => dicts[lang][k] ?? en[k] ?? k, [lang]);
  const value = useMemo(() => ({ lang, setLang, t }), [lang, setLang, t]);
  return <LangCtx.Provider value={value}>{children}</LangCtx.Provider>;
}

export const useLang = () => useContext(LangCtx);
export const useT = () => useContext(LangCtx).t;