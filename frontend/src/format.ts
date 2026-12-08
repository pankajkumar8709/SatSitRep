/** Display formatting. Mirrors backend `format_value` so a number looks the same in the UI, the PDF and the copilot. */
export function indianGroup(n: number): string {
  const neg = n < 0;
  let s = String(Math.abs(Math.round(n)));
  if (s.length > 3) {
    let head = s.slice(0, -3);
    const tail = s.slice(-3);
    const parts: string[] = [];
    while (head.length > 2) { parts.unshift(head.slice(-2)); head = head.slice(0, -2); }
    if (head) parts.unshift(head);
    s = [...parts, tail].join(",");
  }
  return (neg ? "-" : "") + s;
}

export type Unit = "km2" | "km" | "min" | "m" | "count";

export function formatNumber(v: number | null | undefined, unit: Unit = "count"): string {
  if (v == null || Number.isNaN(v)) return "-";
  if (unit === "km2" || unit === "km") return v.toLocaleString("en-IN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return indianGroup(v);
}

export function formatDate(iso: string | null | undefined, lang: "en" | "hi" = "en"): string {
  if (!iso) return "-";
  const d = new Date(iso);
  return d.toLocaleDateString(lang === "hi" ? "hi-IN-u-nu-latn" : "en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" });
}