import { ArrowLeft } from "lucide-react";
import { Link } from "react-router-dom";
import { Brand, LangToggle } from "../components/ui";
import { useLang } from "../i18n";

const SECTIONS = ["sources", "orbit", "gates", "graph", "bridges", "copilot", "limits", "credits"] as const;

export default function About() {
  const { t, lang } = useLang();
  return (
    <div className="min-h-full contour">
      <header className="bg-navy border-b border-hair flex items-center gap-3 px-3 py-2">
        <Link to={`/?lang=${lang}`} className="btn" aria-label={t("nav.back")}><ArrowLeft size={16} /></Link><Brand /><span className="flex-1" /><LangToggle />
      </header>
      <main className="max-w-[760px] mx-auto px-4 py-10">
        <h1 className="font-display text-5xl mb-8">{t("about.title")}</h1>
        {SECTIONS.map((s) => (
          <section key={s} className="mb-7 border-l-2 border-teal pl-4">
            <h2 className="font-display text-2xl">{t(`about.h.${s}` as const)}</h2>
            <p className="text-paper/90 mt-1">{t(`about.p.${s}` as const)}</p>
          </section>
        ))}
      </main>
    </div>
  );
}