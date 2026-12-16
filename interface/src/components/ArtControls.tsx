"use client";

import { useId, useState, type ReactNode } from "react";
import { cx } from "@/components/ui";
import { AMBITIONS, CONTROLS, DIALS, METHODS, type ControlKey, type DialKey } from "@/lib/artDirection";
import type { Controls } from "@/lib/directions";

/** A tiny picture of each level, so the choice makes sense without design words. Simple
 * line drawings, never generated art. */
function Example({ control, level }: { control: ControlKey; level: string | null }) {
  const clip = useId().replace(/:/g, "");
  const g = (children: ReactNode) => (
    <svg viewBox="0 0 64 44" className="h-10 w-full" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round">
      {children}
    </svg>
  );
  if (level === null) {
    return g(
      <>
        <rect x={14} y={8} width={36} height={28} rx={3} strokeDasharray="3 3" opacity={0.5} />
        <path d="M28 18c0-3 8-3 8 0 0 3-4 3-4 6" opacity={0.6} />
        <circle cx={32} cy={30} r={0.8} fill="currentColor" opacity={0.6} />
      </>,
    );
  }
  const barbell = (
    <>
      <path d="M8 22h48" strokeWidth={2.4} />
      <rect x={13} y={13} width={5} height={18} rx={1} fill="currentColor" />
      <rect x={46} y={13} width={5} height={18} rx={1} fill="currentColor" />
    </>
  );
  const shield = <path d="M32 5l16 6v11c0 9-7 15-16 18-9-3-16-9-16-18V11z" />;
  const crack = <path d="M32 7l-4 9 5 6-4 8 3 8" />;
  switch (`${control}:${level}`) {
    case "interpretation:literal":
      return g(barbell);
    case "interpretation:symbolic":
      return g(
        <>
          {shield}
          {crack}
        </>,
      );
    case "interpretation:abstract":
      return g(
        <>
          <circle cx={24} cy={24} r={11} fill="currentColor" opacity={0.25} />
          <path d="M10 36L50 8M18 40L58 12" />
          <rect x={36} y={22} width={14} height={14} transform="rotate(18 43 29)" />
        </>,
      );
    case "maturity:playful":
      return g(
        <>
          <circle cx={32} cy={24} r={15} />
          <circle cx={26} cy={22} r={4.5} fill="currentColor" />
          <circle cx={38} cy={22} r={4.5} fill="currentColor" />
          <path d="M27 31q5 4 10 0" />
        </>,
      );
    case "maturity:balanced":
      return g(
        <>
          <ellipse cx={32} cy={20} rx={8} ry={10} />
          <path d="M28 19h2M34 19h2M30 26h4M22 42c1-8 6-11 10-11s9 3 10 11" />
        </>,
      );
    case "maturity:mature":
      return g(
        <>
          <path d="M22 40V18c0-8 5-13 10-13s10 5 10 13v22" fill="currentColor" fillOpacity={0.15} />
          <path d="M24 20h16" strokeWidth={2.4} />
          <path d="M32 5v35M25 28l-3 3M25 33l-3 3M42 28l-3 3M42 33l-3 3" opacity={0.7} />
        </>,
      );
    case "intensity:subtle":
      return g(
        <>
          <circle cx={26} cy={24} r={12} fill="currentColor" opacity={0.12} stroke="none" />
          <circle cx={38} cy={22} r={10} fill="currentColor" opacity={0.2} stroke="none" />
        </>,
      );
    case "intensity:bold":
      return g(
        <>
          <rect x={6} y={4} width={52} height={36} rx={2} opacity={0.3} />
          <path d="M20 40l12-30 12 30z" fill="currentColor" />
        </>,
      );
    case "intensity:extreme":
      return g(
        <>
          <path d="M32 22L4 4M32 22L60 4M32 22L4 40M32 22L60 40M32 22L32 2M32 22L2 22M32 22L62 22" opacity={0.6} />
          <path d="M22 40l10-26 10 26z" fill="currentColor" />
        </>,
      );
    case "detail:minimal":
      return g(<circle cx={32} cy={22} r={13} />);
    case "detail:detailed":
      return g(
        <>
          <circle cx={32} cy={22} r={13} />
          <path d="M23 16q9-5 18 0M21 24q11 6 22 0M32 9v26" />
        </>,
      );
    case "detail:intricate":
      return g(
        <>
          <defs>
            <clipPath id={clip}>
              <circle cx={32} cy={22} r={13} />
            </clipPath>
          </defs>
          <circle cx={32} cy={22} r={13} />
          <g clipPath={`url(#${clip})`} strokeWidth={0.8}>
            {Array.from({ length: 12 }, (_, i) => (
              <path key={`a${i}`} d={`M${12 + i * 4} 40L${30 + i * 4} 4`} />
            ))}
            {Array.from({ length: 8 }, (_, i) => (
              <path key={`b${i}`} d={`M${16 + i * 5} 4L${34 + i * 5} 40`} opacity={0.6} />
            ))}
          </g>
        </>,
      );
    case "gym_imagery:none":
      return g(
        <>
          <path d="M32 4v30M24 30h16M32 34v6" strokeWidth={2} />
          <path d="M29 4h6" />
        </>,
      );
    case "gym_imagery:subtle":
      return g(
        <>
          <path d="M28 4v30M20 30h16M28 34v6" strokeWidth={2} />
          <circle cx={50} cy={34} r={6} />
          <circle cx={50} cy={34} r={1.5} fill="currentColor" />
        </>,
      );
    case "gym_imagery:prominent":
      return g(barbell);
    case "anime_influence:subtle":
      return g(<path d="M20 38c0-10 4-14 4-22 0-6 5-10 10-10s8 4 8 9c0 4-3 6-3 9 0 3 4 5 4 14" />);
    case "anime_influence:recognizable":
      return g(
        <>
          <path d="M14 24q18-14 36 0" strokeWidth={2.4} />
          <path d="M18 24q14 8 28 0" />
          <ellipse cx={32} cy={23} rx={6} ry={7} fill="currentColor" />
          <circle cx={34} cy={20} r={1.6} fill="var(--color-ink, #111)" stroke="none" />
        </>,
      );
    case "anime_influence:full_manga":
      return g(
        <>
          <rect x={4} y={4} width={26} height={36} />
          <rect x={34} y={4} width={26} height={16} />
          <rect x={34} y={24} width={26} height={16} />
          <path d="M6 10l20 8M6 18l20 4M6 26l20 0M6 34l20-4" strokeWidth={0.8} />
          {Array.from({ length: 15 }, (_, i) => (
            <circle key={i} cx={38 + (i % 5) * 5} cy={28 + Math.floor(i / 5) * 5} r={0.9} fill="currentColor" stroke="none" />
          ))}
        </>,
      );
    default:
      return g(<rect x={14} y={8} width={36} height={28} rx={3} />);
  }
}

/** The six settings as segmented controls with a picture of each choice. */
export function ArtControls({
  value,
  onChange,
  methods,
  onMethods,
  disabled,
}: {
  value: Partial<Controls>;
  onChange: (c: Controls) => void;
  methods?: string[];
  onMethods?: (m: string[]) => void;
  disabled?: boolean;
}) {
  const [advanced, setAdvanced] = useState(Boolean(methods?.length));
  const dialsSet = Object.values(value.dials ?? {}).filter((v) => v != null).length;
  const [showDials, setShowDials] = useState(dialsSet > 0);
  const set = (key: ControlKey, level: string | null) => onChange({ interpretation: "symbolic", ...value, [key]: level } as Controls);
  const setAmbition = (a: Controls["ambition"]) => onChange({ interpretation: "symbolic", ...value, ambition: a } as Controls);
  const setDial = (key: DialKey, level: number | null) =>
    onChange({ interpretation: "symbolic", ...value, dials: { ...(value.dials ?? {}), [key]: level } } as Controls);
  const ambition = AMBITIONS.find((a) => a.key === value.ambition);
  return (
    <div className="space-y-3" data-testid="art-controls">
      <fieldset className="min-w-0" data-testid="control-ambition">
        <legend className="text-xs text-text">
          Creative ambition <span className="text-mute">· how far the art reaches</span>
        </legend>
        <div className="mt-1 flex flex-wrap gap-1" role="radiogroup" aria-label="Creative ambition">
          {[{ key: null, label: "Auto", hint: "From the output: statement for shirts, minimalist for logos and emblems." }, ...AMBITIONS].map((a) => {
            const on = (value.ambition ?? null) === a.key;
            return (
              <button
                key={a.key ?? "auto"}
                type="button"
                role="radio"
                aria-checked={on}
                disabled={disabled}
                title={a.hint}
                onClick={() => setAmbition(a.key)}
                data-testid={`control-ambition-${a.key ?? "auto"}`}
                className={cx("rounded-md border px-2 py-1 text-[11px]", on ? "border-gold bg-gold/10 text-gold-hi" : "border-line text-mute hover:border-gold/60 hover:text-text")}
              >
                {a.label}
              </button>
            );
          })}
        </div>
        <p className="mt-0.5 text-[11px] text-mute">{ambition ? ambition.hint : "Auto: statement art for shirts and prints, minimalist for logos and small emblems."}</p>
        <button type="button" className="mt-1 text-xs text-gold hover:underline" onClick={() => setShowDials(!showDials)} aria-expanded={showDials}>
          {showDials ? "▾" : "▸"} Fine-tune the ambition{dialsSet ? `: ${dialsSet} set` : ""}
        </button>
        {showDials && (
          <div className="mt-1 grid gap-2 sm:grid-cols-2" data-testid="ambition-dials">
            {DIALS.map((d) => {
              const v = value.dials?.[d.key] ?? null;
              return (
                <div key={d.key} className="text-[11px]" data-testid={`dial-${d.key}`}>
                  <div className="flex items-center justify-between text-text">
                    <span>{d.label}</span>
                    <button type="button" className={cx("text-[10px]", v == null ? "text-gold" : "text-mute hover:text-gold")} disabled={disabled} onClick={() => setDial(d.key, null)}>
                      {v == null ? "Auto" : "Reset"}
                    </button>
                  </div>
                  <input
                    type="range"
                    min={1}
                    max={5}
                    step={1}
                    value={v ?? 3}
                    disabled={disabled}
                    aria-label={d.label}
                    onChange={(e) => setDial(d.key, Number(e.target.value))}
                    className={cx("w-full accent-[var(--color-gold,#c9a227)]", v == null && "opacity-40")}
                  />
                  <div className="flex justify-between text-mute">
                    <span>{d.low}</span>
                    <span>{d.high}</span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        {CONTROLS.map((c) => {
          const current = (value[c.key] as string | null | undefined) ?? (c.key === "interpretation" ? "symbolic" : null);
          const options: { key: string | null; label: string }[] = [...(c.optional ? [{ key: null, label: c.optional }] : []), ...c.levels];
          const chosen = c.levels.find((l) => l.key === current);
          return (
            <fieldset key={c.key} className="min-w-0" data-testid={`control-${c.key}`}>
              <legend className="text-xs text-text">
                {c.label} <span className="text-mute">· {c.hint}</span>
              </legend>
              <div className="mt-1 grid gap-1" style={{ gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` }} role="radiogroup" aria-label={c.label}>
                {options.map((o) => {
                  const on = current === o.key;
                  return (
                    <button
                      key={o.key ?? "none"}
                      type="button"
                      role="radio"
                      aria-checked={on}
                      disabled={disabled}
                      onClick={() => set(c.key, o.key)}
                      data-testid={`control-${c.key}-${o.key ?? "open"}`}
                      title={o.key ? c.levels.find((l) => l.key === o.key)?.hint : "Let the direction and the brief decide"}
                      className={cx(
                        "flex flex-col items-center rounded-md border px-1 pb-1 pt-1.5 text-[11px] leading-tight",
                        on ? "border-gold bg-gold/10 text-gold-hi" : "border-line text-mute hover:border-gold/60 hover:text-text",
                      )}
                    >
                      <Example control={c.key} level={o.key} />
                      <span className="mt-0.5">{o.label}</span>
                    </button>
                  );
                })}
              </div>
              <p className="mt-0.5 text-[11px] text-mute">{chosen ? chosen.hint : c.optional === "Open" ? "Left open: the direction and brief decide." : "Off: not part of this direction."}</p>
            </fieldset>
          );
        })}
      </div>
      {onMethods && (
        <div className="text-xs">
          <button type="button" className="text-gold hover:underline" onClick={() => setAdvanced(!advanced)} aria-expanded={advanced}>
            {advanced ? "▾" : "▸"} Interpretation methods (advanced){methods?.length ? `: ${methods.length} chosen` : ""}
          </button>
          {advanced && (
            <div className="mt-1 space-y-1">
              <p className="text-mute">Leave all off to rotate through the methods that fit the Interpretation setting. Pick some to use only those.</p>
              <div className="flex flex-wrap gap-1" data-testid="interpretation-methods">
                {METHODS.map((m) => {
                  const on = methods?.includes(m.key) ?? false;
                  return (
                    <button
                      key={m.key}
                      type="button"
                      aria-pressed={on}
                      title={m.hint}
                      disabled={disabled}
                      onClick={() => onMethods(on ? (methods ?? []).filter((x) => x !== m.key) : [...(methods ?? []), m.key])}
                      className={cx("rounded-full border px-2 py-0.5 text-[11px]", on ? "border-gold bg-gold/10 text-gold" : "border-line text-mute hover:border-gold/60")}
                    >
                      {m.label}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
