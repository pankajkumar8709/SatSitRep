import { Link } from "react-router-dom";
import { useT } from "../i18n";

export default function NotFound() {
  const t = useT();
  return (
    <div className="h-full grid place-items-center contour p-6 text-center">
      <div><p className="num text-8xl text-tealhi">404</p><h1 className="font-display text-3xl">{t("notfound.title")}</h1>
        <Link to="/" className="btn btn-primary mt-4">{t("notfound.back")}</Link></div>
    </div>
  );
}