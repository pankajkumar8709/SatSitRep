import { MapPin, Send, Trash2, X } from "lucide-react";
import { useRef, useState } from "react";
import { useHealth, useSuggestions } from "../api/hooks";
import { ApiFailure, post } from "../api/client";
import type { AskResponse, Segment } from "../api/types";
import { useLang, useT } from "../i18n";
import { SourceChip } from "./Source";
import { Spinner } from "./ui";

interface Msg { id: number; q: string; resp?: AskResponse; err?: string; pending?: boolean }

function Answer({ segs, onPlace }: { segs: Segment[]; onPlace: (lon: number, lat: number, name: string) => void }) {
  const t = useT();
  return (
    <p className="leading-relaxed whitespace-pre-wrap">
      {segs.map((s, i) => {
        if (s.type === "text") return <span key={i}>{s.text}</span>;
        if (s.type === "figure") return <span key={i} className="whitespace-nowrap"><span className="num text-xl text-paper">{s.value}</span>{s.unit && <span className="text-mute"> {s.unit}</span>} <SourceChip id={s.query_id} /></span>;
        return (
          <span key={i} className="whitespace-nowrap font-semibold">{s.name}{" "}
            {s.lon != null && s.lat != null && <button className="chip" onClick={() => onPlace(s.lon!, s.lat!, s.name)} aria-label={`${t("copilot.show")}: ${s.name}`}><MapPin size={11} aria-hidden />{t("copilot.show")}</button>}{" "}
            <SourceChip id={s.query_id} />
          </span>
        );
      })}
    </p>
  );
}

export function CopilotDrawer({ slug, onClose, onPlace }: { slug: string; onClose: () => void; onPlace: (lon: number, lat: number, name: string) => void }) {
  const { lang, t } = useLang();
  const sugg = useSuggestions();
  const health = useHealth();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [code, setCode] = useState("");
  const [needCode, setNeedCode] = useState(false);
  const seq = useRef(0);
  const live = health.data?.llm ?? "template";

  const ask = async (q: string, key?: string) => {
    if (!q.trim()) return;
    const id = ++seq.current;
    setMsgs((m) => [...m, { id, q, pending: true }]);
    setText("");
    try {
      const resp = await post<AskResponse>("/copilot/ask", { event_id: slug, question: q, lang, question_key: key ?? null }, code ? { "X-Access-Code": code } : {});
      setMsgs((m) => m.map((x) => (x.id === id ? { ...x, resp, pending: false } : x)));
    } catch (e) {
      if (e instanceof ApiFailure && e.code === "ACCESS_CODE") setNeedCode(true);
      setMsgs((m) => m.map((x) => (x.id === id ? { ...x, err: e instanceof ApiFailure ? `${e.message} ${e.action}` : t("state.error"), pending: false } : x)));
    }
  };

  const pill = live === "live" ? t("copilot.live") : t("copilot.offline");
  return (
    <aside className="flex flex-col h-full bg-navy border-l border-hair" aria-label={t("copilot.title")}>
      <header className="flex items-center justify-between gap-2 p-3 border-b border-hair">
        <h2 className="font-display text-2xl">{t("copilot.title")}</h2>
        <span className={`text-xs font-semibold border rounded px-2 py-1 ${live === "template" ? "text-amber border-amber" : "text-tealhi border-teal"}`}>{pill}</span>
        <div className="flex gap-1">
          <button className="btn !min-h-[44px] !px-3" onClick={() => setMsgs([])} aria-label={t("copilot.clear")}><Trash2 size={16} /></button>
          <button className="btn !min-h-[44px] !px-3" onClick={onClose} aria-label={t("source.close")}><X size={18} /></button>
        </div>
      </header>
      <div className="flex-1 overflow-auto p-3 space-y-4" aria-live="polite">
        <p className="text-sm text-mute">{t("copilot.intro")}</p>
        {!msgs.length && (
          <div>
            <h3 className="text-xs uppercase tracking-wide text-mute mb-2">{t("copilot.suggested")}</h3>
            <div className="flex flex-wrap gap-2">
              {(sugg.data ?? []).map((s) => <button key={s.key} className="btn !min-h-[44px] text-sm text-left" onClick={() => ask(lang === "hi" ? s.hi : s.en, s.key)}>{lang === "hi" ? s.hi : s.en}</button>)}
            </div>
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className="space-y-2">
            <div className="text-right"><span className="inline-block bg-navy2 border border-hair rounded px-3 py-2 text-sm">{m.q}</span></div>
            <div className="plate p-3">
              {m.pending && <Spinner label={t("copilot.thinking")} />}
              {m.err && <p className="text-signal text-sm">{m.err}</p>}
              {m.resp && <><Answer segs={m.resp.segments} onPlace={onPlace} />
                <div className="mt-2 text-xs text-mute">{m.resp.cached ? t("copilot.cached") : m.resp.mode === "template" ? t("copilot.template") : t("copilot.live")}</div></>}
            </div>
          </div>
        ))}
        {msgs.length > 0 && (
          <div className="flex flex-wrap gap-2">{(sugg.data ?? []).slice(0, 4).map((s) => <button key={s.key} className="chip !min-h-[32px]" onClick={() => ask(lang === "hi" ? s.hi : s.en, s.key)}>{lang === "hi" ? s.hi : s.en}</button>)}</div>
        )}
      </div>
      <form className="p-3 border-t border-hair flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); ask(text); }}>
        {needCode && <input className="bg-ink border border-hair rounded px-3 min-h-[44px]" placeholder={t("copilot.access")} value={code} onChange={(e) => setCode(e.target.value)} aria-label={t("copilot.access")} />}
        <div className="flex gap-2">
          <input className="flex-1 bg-ink border border-hair rounded px-3 min-h-[44px]" value={text} onChange={(e) => setText(e.target.value)} placeholder={t("copilot.placeholder")} aria-label={t("copilot.placeholder")} maxLength={400} />
          <button className="btn btn-primary" type="submit" aria-label={t("copilot.send")}><Send size={16} aria-hidden />{t("copilot.send")}</button>
        </div>
      </form>
    </aside>
  );
}