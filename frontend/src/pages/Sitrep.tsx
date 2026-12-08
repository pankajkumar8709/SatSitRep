import { ArrowLeft, ClipboardCopy, Download } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { API, ApiFailure, get, postBlob } from "../api/client";
import { Brand, ErrorBox, LangToggle, Spinner } from "../components/ui";
import { useLang } from "../i18n";

export default function Sitrep() {
  const { slug = "" } = useParams();
  const { t, lang, setLang } = useLang();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [copied, setCopied] = useState(false);

  const download = async () => {
    setBusy(true); setErr(null);
    try {
      const blob = await postBlob(`/events/${slug}/sitrep`, { lang });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `sitrep-${slug}-${lang}.pdf`;
      a.click();
      URL.revokeObjectURL(a.href);
    } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const copy = async () => {
    try {
      const r = await get<{ text: string }>(`/events/${slug}/sitrep/text?lang=${lang}`);
      await navigator.clipboard.writeText(r.text);
      setCopied(true); window.setTimeout(() => setCopied(false), 2000);
    } catch (e) { setErr(e instanceof ApiFailure ? e : new Error("copy")); }
  };

  return (
    <div className="h-full flex flex-col">
      <header className="shrink-0 bg-navy border-b border-hair flex flex-wrap items-center gap-3 px-3 py-2">
        <Link to={`/e/${slug}?lang=${lang}`} className="btn"><ArrowLeft size={16} aria-hidden />{t("sitrep.back")}</Link>
        <div className="hidden sm:block"><Brand /></div>
        <h1 className="font-display text-2xl flex-1">{t("sitrep.title")}</h1>
        <LangToggle />
        <button className="btn" onClick={copy}><ClipboardCopy size={16} aria-hidden />{copied ? t("sitrep.copied") : t("sitrep.copy")}</button>
        <button className="btn btn-primary" onClick={download} disabled={busy}><Download size={16} aria-hidden />{busy ? t("sitrep.preparing") : t("sitrep.download")}</button>
      </header>
      {!!err && <div className="p-3"><ErrorBox error={err} /></div>}
      <div className="flex-1 min-h-0 bg-ink p-3 grid place-items-center overflow-auto">
        <div className="bg-white shadow-none border border-hair w-full max-w-[820px] h-full min-h-[560px]">
          <iframe key={`${slug}-${lang}`} title={t("sitrep.preview")} src={`${API}/events/${slug}/sitrep/preview?lang=${lang}`} className="w-full h-full" onError={() => setLang(lang)} />
        </div>
        {busy && <Spinner label={t("sitrep.preparing")} />}
      </div>
    </div>
  );
}