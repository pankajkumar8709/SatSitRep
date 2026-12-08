import { animate } from "motion/react";
import { useEffect, useRef } from "react";
import { formatNumber, type Unit } from "../format";
import { useReducedMotion } from "../prefs";
import { SourceChip } from "./Source";

function CountUp({ value, unit, still }: { value: number; unit: Unit; still: boolean }) {
  const ref = useRef<HTMLSpanElement>(null);
  const done = useRef(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (still || done.current) { el.textContent = formatNumber(value, unit); return; }
    done.current = true;
    const c = animate(0, value, { duration: 0.8, ease: [0.2, 0.8, 0.2, 1], onUpdate: (v) => { el.textContent = formatNumber(unit === "km2" || unit === "km" ? v : Math.round(v), unit); }, onComplete: () => { el.textContent = formatNumber(value, unit); } });
    return () => c.stop();
  }, [value, unit, still]);
  // the final value is in the DOM and aria-label from the first render; the count-up is visual only
  return <span ref={ref} aria-label={formatNumber(value, unit)}>{formatNumber(value, unit)}</span>;
}

interface Props { label: string; value: number | null | undefined; unit?: Unit; unitLabel?: string; queryId?: number | null; tone?: "amber" | "red"; active?: boolean; onClick?: () => void; lite?: boolean }

export function GaugePlate({ label, value, unit = "count", unitLabel, queryId, tone, active, onClick, lite }: Props) {
  const reduced = useReducedMotion();
  const body = (
    <>
      <div className="text-[11px] uppercase tracking-[0.08em] text-mute text-left font-semibold">{label}</div>
      <div className="flex items-baseline gap-1.5 mt-0.5">
        <span className="num text-[40px] leading-none text-paper">{value == null ? "-" : <CountUp value={value} unit={unit} still={reduced || !!lite} />}</span>
        {unitLabel && <span className="text-mute text-sm">{unitLabel}</span>}
      </div>
    </>
  );
  return (
    <div className="plate p-3 min-w-[172px] snap-start flex-1" data-active={active ? "true" : "false"} data-tone={tone}>
      {onClick ? <button className="w-full text-left" onClick={onClick} aria-pressed={active}>{body}</button> : body}
      <div className="mt-1.5 min-h-[22px]"><SourceChip id={queryId} /></div>
    </div>
  );
}