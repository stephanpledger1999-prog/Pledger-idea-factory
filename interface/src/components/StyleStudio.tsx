"use client";

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { assetUrl, get, send, type Job } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, ErrorBox, cx, input } from "@/components/ui";
import {
  EMPTY_BLEND,
  MAX_PICKS,
  PALETTE_KEYS,
  addCustom,
  applySuggestion,
  archivePreset,
  asBlend,
  extractStyles,
  extractions,
  hasPick,
  influenceWord,
  isEmpty,
  listPresets,
  loadLibrary,
  makeThumbnails,
  previewBlend,
  recommend,
  remember,
  removePick,
  savePreset,
  setFavorite,
  setPrimary,
  surprise,
  togglePick,
  updatePick,
  type Blend,
  type BlendPreview,
  type Extraction,
  type StyleView,
} from "@/lib/visualStyles";

/** A small drawn swatch for a style that has no sample image yet: a pattern in the
 * style's colours. It is labelled as a swatch, never shown as generated art. */
export function Swatch({ pattern, colors, className }: { pattern: string; colors: string[]; className?: string }) {
  const [a = "#1a1a1a", b = "#c9a227", c = b] = colors;
  const lines = (n: number, f: (i: number) => ReactNode) => Array.from({ length: n }, (_, i) => f(i));
  let body: ReactNode;
  switch (pattern) {
    case "lines":
      body = lines(7, (i) => <path key={i} d={`M4 ${8 + i * 5}h56`} stroke={b} strokeWidth={1.2} />);
      break;
    case "hatch":
      body = lines(10, (i) => <path key={i} d={`M${i * 8 - 20} 44L${i * 8 + 10} 0`} stroke={b} strokeWidth={1.2} />);
      break;
    case "crosshatch":
      body = (
        <>
          {lines(10, (i) => <path key={`a${i}`} d={`M${i * 8 - 20} 44L${i * 8 + 10} 0`} stroke={b} strokeWidth={1} />)}
          {lines(10, (i) => <path key={`b${i}`} d={`M${i * 8 - 10} 0L${i * 8 + 20} 44`} stroke={b} strokeWidth={1} opacity={0.7} />)}
        </>
      );
      break;
    case "dots":
    case "halftone":
      body = lines(48, (i) => {
        const x = (i % 8) * 8 + 4;
        const y = Math.floor(i / 8) * 7 + 4;
        const r = pattern === "halftone" ? 0.6 + (x / 64) * 2.6 : 1.2;
        return <circle key={i} cx={x} cy={y} r={r} fill={b} />;
      });
      break;
    case "grain":
      body = lines(70, (i) => <circle key={i} cx={(i * 37) % 64} cy={(i * 23) % 44} r={0.7} fill={b} opacity={0.6 + ((i * 7) % 4) / 10} />);
      break;
    case "brush":
    case "drip":
      body = (
        <>
          <path d="M6 30C18 10 30 34 42 16S58 20 60 12" stroke={b} strokeWidth={6} strokeLinecap="round" fill="none" />
          {pattern === "drip" && lines(4, (i) => <path key={i} d={`M${16 + i * 12} 24v${8 + (i % 2) * 8}`} stroke={b} strokeWidth={2.5} strokeLinecap="round" />)}
        </>
      );
      break;
    case "blocks":
    case "flat":
      body = (
        <>
          <rect x={8} y={8} width={22} height={28} fill={b} />
          <rect x={34} y={14} width={22} height={22} fill={c} opacity={0.8} />
        </>
      );
      break;
    case "grid":
    case "circuit":
      body = (
        <>
          {lines(8, (i) => <path key={`v${i}`} d={`M${i * 8 + 4} 0v44`} stroke={b} strokeWidth={0.6} opacity={0.6} />)}
          {lines(6, (i) => <path key={`h${i}`} d={`M0 ${i * 8 + 4}h64`} stroke={b} strokeWidth={0.6} opacity={0.6} />)}
          {pattern === "circuit" && <path d="M4 36h16v-16h20v-12h20" stroke={c} strokeWidth={1.6} fill="none" />}
        </>
      );
      break;
    case "gears":
      body = (
        <>
          <circle cx={24} cy={22} r={11} stroke={b} strokeWidth={3} strokeDasharray="4 3" fill="none" />
          <circle cx={44} cy={26} r={7} stroke={c} strokeWidth={3} strokeDasharray="3 2" fill="none" />
        </>
      );
      break;
    case "arches":
      body = lines(3, (i) => <path key={i} d={`M${10 + i * 16} 40V20a7 9 0 0 1 14 0v20`} stroke={b} strokeWidth={1.5} fill="none" />);
      break;
    case "ornament":
      body = (
        <>
          <path d="M32 6c8 8 8 24 0 32-8-8-8-24 0-32z" stroke={b} strokeWidth={1.4} fill="none" />
          <path d="M8 22c8-8 16-8 24 0 8-8 16-8 24 0-8 8-16 8-24 0-8 8-16 8-24 0z" stroke={c} strokeWidth={1.2} fill="none" />
        </>
      );
      break;
    case "cracks":
    case "shards":
      body = <path d="M30 2l-6 12 8 8-10 10 6 10M32 22l16-6 10 6M24 14L8 10" stroke={b} strokeWidth={1.4} fill="none" />;
      break;
    case "veins":
      body = <path d="M2 30C14 26 18 12 30 14s20 18 32 10M12 40c10-6 16-6 26 2" stroke={b} strokeWidth={1.2} fill="none" opacity={0.8} />;
      break;
    case "glow":
      body = (
        <>
          <circle cx={32} cy={22} r={16} fill={b} opacity={0.2} />
          <circle cx={32} cy={22} r={9} fill={b} opacity={0.45} />
          <circle cx={32} cy={22} r={4} fill={c} />
        </>
      );
      break;
    case "smoke":
    case "waves":
      body = lines(4, (i) => <path key={i} d={`M0 ${10 + i * 8}q8 -6 16 0t16 0t16 0t16 0`} stroke={b} strokeWidth={1.4} fill="none" opacity={pattern === "smoke" ? 0.35 + i * 0.15 : 1} />);
      break;
    case "gradient":
      body = (
        <>
          <defs>
            <linearGradient id={`g-${b.slice(1)}-${c.slice(1)}`} x1="0" x2="1">
              <stop offset="0" stopColor={b} />
              <stop offset="1" stopColor={c} />
            </linearGradient>
          </defs>
          <rect x={0} y={0} width={64} height={44} fill={`url(#g-${b.slice(1)}-${c.slice(1)})`} />
        </>
      );
      break;
    case "rays":
      body = lines(9, (i) => <path key={i} d={`M32 44L${i * 8} 0`} stroke={b} strokeWidth={1.2} />);
      break;
    case "stencil":
      body = (
        <>
          <rect x={10} y={12} width={44} height={20} fill={b} />
          <path d="M22 12v20M42 12v20" stroke={a} strokeWidth={3} />
        </>
      );
      break;
    case "scribble":
      body = <path d="M6 30c6-20 10 10 16-8s8 18 14 2 8 14 14 0 6 10 8 4" stroke={b} strokeWidth={1.3} fill="none" />;
      break;
    default: // figure
      body = (
        <>
          <circle cx={32} cy={13} r={6} stroke={b} strokeWidth={1.6} fill="none" />
          <path d="M20 40c0-10 5-17 12-17s12 7 12 17" stroke={b} strokeWidth={1.6} fill="none" />
          <path d="M12 40h40" stroke={c} strokeWidth={1} opacity={0.6} />
        </>
      );
  }
  return (
    <svg viewBox="0 0 64 44" className={className} aria-hidden="true">
      <rect x={0} y={0} width={64} height={44} fill={a} />
      {body}
    </svg>
  );
}

function StyleImage({ style, className }: { style: StyleView; className?: string }) {
  if (style.thumbnail) return <img src={assetUrl(style.thumbnail)} alt="" className={cx("object-cover", className)} />;
  return <Swatch pattern={style.swatch.pattern} colors={style.swatch.colors} className={className} />;
}

export interface StyleContext {
  directionId?: string | null;
  projectId?: string | null;
  artworkId?: string | null;
  /** The brief, idea or design description used by AI recommend. */
  text?: string;
  controls?: Record<string, unknown> | null;
  garments?: string[];
  placement?: string;
}

/**
 * The Visual Style Studio panel: browse, pick and blend styles. Controlled: `value` is the
 * blend, `onChange` gets every edit. Collapsible; shows the chosen styles as chips when closed.
 */
export function StyleStudio({
  value,
  onChange,
  context,
  title = "Styles",
  badge,
  startOpen = false,
  footer,
  testId = "style-studio",
}: {
  value: Blend | null | undefined;
  onChange: (b: Blend) => void;
  context?: StyleContext;
  title?: string;
  badge?: ReactNode;
  startOpen?: boolean;
  footer?: ReactNode;
  testId?: string;
}) {
  const { operator } = useOperator();
  const blend = useMemo(() => asBlend(value ?? EMPTY_BLEND), [value]);
  const [open, setOpen] = useState(startOpen);
  const lib = useData(() => loadLibrary(operator), [operator]);
  const styles = lib.data?.styles ?? [];
  const byKey = useMemo(() => new Map(styles.map((s) => [s.key, s])), [styles]);
  const act = useAction();
  const [reasons, setReasons] = useState<string[] | null>(null);

  // What the engine will do with the current blend, refreshed as it changes.
  const [preview, setPreview] = useState<BlendPreview | null>(null);
  const key = JSON.stringify(blend);
  const latest = useRef(key);
  latest.current = key;
  useEffect(() => {
    if (!open || isEmpty(blend)) return setPreview(null);
    const t = setTimeout(() => {
      previewBlend(blend)
        .then((p) => latest.current === key && setPreview(p))
        .catch(() => latest.current === key && setPreview(null));
    }, 250);
    return () => clearTimeout(t);
  }, [key, open]);

  const nameOf = (k: string) => byKey.get(k)?.name ?? k.replace(/_/g, " ");
  const active = (blend.picks ?? []).filter((p) => !p.excluded && p.influence > 0);
  const avoided = (blend.picks ?? []).filter((p) => p.excluded);
  const needsPalette = active.some((p) => PALETTE_KEYS.has(p.key));

  const doSurprise = () =>
    act.run(async () => {
      const p = await surprise(blend);
      setReasons(null);
      onChange(asBlend(p.blend));
    });
  const doRecommend = () =>
    act.run(async () => {
      const r = await recommend({
        blend,
        direction_id: context?.directionId ?? null,
        artwork_id: context?.artworkId ?? null,
        text: context?.text ?? "",
        controls: context?.controls ?? null,
        garments: context?.garments ?? [],
        placement: context?.placement ?? "",
        person: operator || null,
      });
      setReasons([...r.reasons, r.method]);
      onChange(asBlend(r.blend));
    });

  const summary = active.length
    ? active
        .slice()
        .sort((a, b) => (a.key === blend.primary ? -1 : b.key === blend.primary ? 1 : b.influence - a.influence))
        .map((p) => `${nameOf(p.key)}${p.key === blend.primary ? " ★" : ""} ${p.influence}%`)
        .join(" + ")
    : "";

  return (
    <div className="rounded-md border border-line" data-testid={testId}>
      <button type="button" className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="min-w-0">
          <span className="text-gold">
            {open ? "▾" : "▸"} {title}
          </span>{" "}
          <span className="text-xs text-mute" data-testid="style-summary">
            {summary || "None chosen: the direction's look decides"}
          </span>
        </span>
        {badge}
      </button>
      {open && (
        <div className="space-y-3 border-t border-line p-3 text-sm">
          <SelectedChips blend={blend} onChange={onChange} nameOf={nameOf} />
          {avoided.length > 0 && (
            <p className="text-xs text-mute">
              Avoiding: {avoided.map((p) => nameOf(p.key)).join(", ")}{" "}
              <span className="text-[11px]">(click a chip&apos;s “avoid” again to use it)</span>
            </p>
          )}
          {needsPalette && <PaletteInput blend={blend} onChange={onChange} />}

          <div className="flex flex-wrap items-center gap-2">
            <Button small onClick={() => void doSurprise()} disabled={act.busy} title="Pick a compatible mix at random; locked styles stay">
              🎲 Surprise me
            </Button>
            <Button small onClick={() => void doRecommend()} disabled={act.busy} title="Suggest styles for this design, audience, garment and direction">
              ✦ AI recommend
            </Button>
            {!isEmpty(blend) && (
              <Button small tone="ghost" onClick={() => onChange({ ...EMPTY_BLEND, picks: (blend.picks ?? []).filter((p) => p.locked) })}>
                Clear (keep locked)
              </Button>
            )}
            <Presets blend={blend} onLoad={(b) => onChange(b)} />
          </div>
          {reasons && reasons.length > 0 && (
            <ul className="list-disc space-y-0.5 pl-5 text-xs text-mute" data-testid="style-reasons">
              {reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
          <ErrorBox error={act.error} />

          {preview && <BlendPlan preview={preview} onChange={(b) => onChange(b)} blend={blend} nameOf={nameOf} />}

          <Browser
            styles={styles}
            categories={lib.data?.categories ?? []}
            blend={blend}
            onToggle={(k) => onChange(togglePick(blend, k))}
            onFavorite={(s) =>
              act.run(async () => {
                await setFavorite(s.key, !s.favorite, operator);
                await lib.reload();
              })
            }
            loading={lib.loading}
            error={lib.error}
            thumbnailsMade={lib.data?.thumbnails_made ?? 0}
          />

          <Advanced
            blend={blend}
            onChange={onChange}
            onLibraryChanged={() => void lib.reload()}
            projectId={context?.projectId ?? null}
            missingThumbnails={styles.filter((s) => !s.thumbnail).length}
          />
          {footer}
        </div>
      )}
    </div>
  );
}

function SelectedChips({ blend, onChange, nameOf }: { blend: Blend; onChange: (b: Blend) => void; nameOf: (k: string) => string }) {
  const picks = blend.picks ?? [];
  if (!picks.length) return <p className="text-xs text-mute">Pick styles below. Pick several to blend them: the first one leads, and each slider sets how strongly a style shows.</p>;
  return (
    <ul className="space-y-1.5" data-testid="style-chips">
      {picks.map((p) => (
        <li
          key={p.key}
          data-testid={`chip-${p.key}`}
          className={cx("flex flex-wrap items-center gap-2 rounded-md border px-2 py-1", p.excluded ? "border-bad/40 bg-bad/5 opacity-70" : p.key === blend.primary ? "border-gold/70 bg-gold/10" : "border-line bg-panel")}
        >
          <button
            type="button"
            className={cx("text-base leading-none", p.key === blend.primary ? "text-gold" : "text-mute hover:text-gold")}
            title={p.key === blend.primary ? "Leads the piece" : "Make this the lead style"}
            aria-label={`Make ${nameOf(p.key)} the lead style`}
            aria-pressed={p.key === blend.primary}
            onClick={() => onChange(setPrimary(blend, p.key))}
            disabled={p.excluded}
          >
            ★
          </button>
          <span className={cx("min-w-[7rem] font-medium", p.excluded && "line-through")}>{nameOf(p.key)}</span>
          {!p.excluded && (
            <label className="flex flex-1 items-center gap-2 text-xs text-mute">
              <input
                type="range"
                min={0}
                max={100}
                step={5}
                value={p.influence}
                onChange={(e) => onChange(updatePick(blend, p.key, { influence: Number(e.target.value) }))}
                aria-label={`${nameOf(p.key)} influence`}
                className="min-w-[6rem] flex-1 accent-[var(--color-gold,#c9a227)]"
              />
              <span className="w-24 tabular-nums">
                {p.influence}% {influenceWord(p.influence)}
              </span>
            </label>
          )}
          <span className="ml-auto flex items-center gap-2 text-xs">
            <button type="button" className={cx(p.locked ? "text-gold" : "text-mute hover:text-gold")} aria-pressed={p.locked} onClick={() => onChange(updatePick(blend, p.key, { locked: !p.locked }))} title="Locked styles stay when you press Surprise me or Clear">
              {p.locked ? "🔒 locked" : "🔓 lock"}
            </button>
            <button type="button" className={cx(p.excluded ? "text-bad" : "text-mute hover:text-bad")} aria-pressed={p.excluded} onClick={() => onChange(updatePick(blend, p.key, { excluded: !p.excluded }))} title="Tell the artist to stay away from this style">
              {p.excluded ? "avoided" : "avoid"}
            </button>
            <button type="button" className="text-mute hover:text-bad" onClick={() => onChange(removePick(blend, p.key))} aria-label={`Remove ${nameOf(p.key)}`}>
              ✕
            </button>
          </span>
        </li>
      ))}
    </ul>
  );
}

function PaletteInput({ blend, onChange }: { blend: Blend; onChange: (b: Blend) => void }) {
  const [text, setText] = useState((blend.palette ?? []).join(", "));
  useEffect(() => setText((blend.palette ?? []).join(", ")), [(blend.palette ?? []).join("|")]);
  return (
    <label className="block text-xs text-mute">
      Colours to use (names or hex, comma separated)
      <input
        className={`${input} mt-1 w-full`}
        value={text}
        maxLength={300}
        placeholder="bone white, ink black, aged gold"
        onChange={(e) => setText(e.target.value)}
        onBlur={() =>
          onChange({
            ...blend,
            palette: text
              .split(",")
              .map((c) => c.trim())
              .filter(Boolean)
              .slice(0, 8),
          })
        }
        data-testid="style-palette"
      />
    </label>
  );
}

function BlendPlan({ preview, blend, onChange, nameOf }: { preview: BlendPreview; blend: Blend; onChange: (b: Blend) => void; nameOf: (k: string) => string }) {
  const [wording, setWording] = useState(false);
  return (
    <div className="space-y-2 rounded-md border border-line bg-panel p-2" data-testid="blend-plan">
      <div className="text-xs font-semibold text-text">How they will be combined</div>
      <ul className="grid gap-1 text-xs sm:grid-cols-2">
        {preview.plan.map((a) => (
          <li key={a.aspect}>
            <span className="text-mute">{a.label}:</span> <span className="text-text">{a.owner_name}</span>
            {a.support.length > 0 && <span className="text-mute"> with {a.support.map(nameOf).join(", ")}</span>}
          </li>
        ))}
      </ul>
      {preview.conflicts.length > 0 && (
        <ul className="space-y-1.5" data-testid="style-conflicts">
          {preview.conflicts.map((c) => (
            <li key={`${c.severity}-${c.keys.join("-")}`} className="text-xs">
              <Badge tone={c.severity === "clash" ? "bad" : c.severity === "tension" ? "warn" : "plain"}>{c.severity}</Badge> <span className="text-text">{c.names.join(" + ")}</span>: <span className="text-mute">{c.advice}</span>
            </li>
          ))}
        </ul>
      )}
      {preview.suggestions.length > 0 && (
        <div className="flex flex-wrap gap-1.5 text-xs" data-testid="style-suggestions">
          {preview.suggestions.slice(0, 6).map((s) => (
            <button
              key={`${s.kind}-${s.key}-${s.replaces ?? ""}`}
              type="button"
              className="rounded-full border border-line px-2 py-0.5 text-mute hover:border-gold hover:text-gold"
              title={s.why}
              onClick={() => onChange(applySuggestion(blend, s))}
            >
              {s.kind === "remove" ? `Remove ${s.name}` : s.kind === "swap" && s.replaces ? `Swap ${nameOf(s.replaces)} → ${s.name}` : `+ ${s.name}`}
            </button>
          ))}
        </div>
      )}
      <button type="button" className="text-[11px] text-mute hover:text-gold" onClick={() => setWording(!wording)} aria-expanded={wording}>
        {wording ? "▾" : "▸"} Exact wording sent to the artist
      </button>
      {wording && (
        <div className="space-y-1 text-[11px] text-mute" data-testid="style-wording">
          <p>
            <span className="text-text">Image:</span> {preview.render}
          </p>
          <p className="whitespace-pre-wrap">
            <span className="text-text">Reasoning:</span> {preview.settings}
          </p>
          {preview.critique.length > 0 && (
            <p>
              <span className="text-text">Review checks:</span> {preview.critique.join(" ")}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

const FAVORITES = "__favorites";
const SELECTED = "__selected";

function Browser({
  styles,
  categories,
  blend,
  onToggle,
  onFavorite,
  loading,
  error,
  thumbnailsMade,
}: {
  styles: StyleView[];
  categories: { key: string; label: string; hint: string }[];
  blend: Blend;
  onToggle: (key: string) => void;
  onFavorite: (s: StyleView) => void;
  loading: boolean;
  error: string | null;
  thumbnailsMade: number;
}) {
  const [cat, setCat] = useState<string>(categories[0]?.key ?? "style");
  const [q, setQ] = useState("");
  const [preview, setPreviewStyle] = useState<StyleView | null>(null);
  const full = (blend.picks ?? []).length >= MAX_PICKS;
  const shown = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return styles.filter((s) => {
      if (words.length) {
        const hay = `${s.name} ${s.description} ${s.tags.join(" ")} ${s.category}`.toLowerCase();
        return words.every((w) => hay.includes(w));
      }
      if (cat === FAVORITES) return s.favorite;
      if (cat === SELECTED) return hasPick(blend, s.key);
      return s.category === cat;
    });
  }, [styles, q, cat, blend]);
  const tabs = [...categories.map((c) => ({ key: c.key, label: c.label })), { key: FAVORITES, label: "★ Favorites" }, { key: SELECTED, label: `Chosen (${(blend.picks ?? []).length})` }];
  const hint = categories.find((c) => c.key === cat)?.hint;
  return (
    <div className="space-y-2" data-testid="style-browser">
      <div className="flex flex-wrap items-center gap-1.5">
        {tabs.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => {
              setCat(t.key);
              setQ("");
            }}
            className={cx("rounded-full border px-2.5 py-0.5 text-xs", cat === t.key && !q ? "border-gold bg-gold/10 text-gold-hi" : "border-line text-mute hover:border-gold/60")}
            aria-pressed={cat === t.key && !q}
          >
            {t.label}
          </button>
        ))}
        <input className={`${input} ml-auto w-44 text-xs`} placeholder="Search styles" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search styles" />
      </div>
      {hint && !q && <p className="text-[11px] text-mute">{hint}</p>}
      {thumbnailsMade === 0 && styles.length > 0 && <p className="text-[11px] text-mute">Cards show drawn swatches until sample images are made (Advanced, below).</p>}
      <ErrorBox error={error} />
      {loading && !styles.length ? (
        <p className="text-xs text-mute">Loading styles…</p>
      ) : shown.length === 0 ? (
        <p className="text-xs text-mute">{cat === FAVORITES && !q ? "No favorites yet: press ☆ on a card." : "No styles match."}</p>
      ) : (
        <div className="grid max-h-[26rem] grid-cols-2 gap-2 overflow-y-auto pr-1 sm:grid-cols-3 lg:grid-cols-4">
          {shown.map((s) => {
            const on = hasPick(blend, s.key);
            return (
              <div key={s.key} className={cx("group relative rounded-md border text-left", on ? "border-gold bg-gold/10" : "border-line bg-panel hover:border-gold/60")} data-testid={`style-card-${s.key}`}>
                <button type="button" className="block w-full text-left disabled:opacity-50" onClick={() => onToggle(s.key)} aria-pressed={on} disabled={!on && full} title={!on && full ? `Up to ${MAX_PICKS} styles` : s.look}>
                  <div className="relative">
                    <StyleImage style={s} className="h-16 w-full rounded-t-md" />
                    {!s.thumbnail && <span className="absolute bottom-0.5 left-1 rounded bg-ink/70 px-1 text-[9px] text-mute">swatch</span>}
                    {on && <span className="absolute right-1 top-0.5 rounded bg-gold px-1 text-[10px] font-semibold text-ink">✓</span>}
                  </div>
                  <div className="p-1.5">
                    <div className="flex items-center gap-1 text-xs font-semibold text-text">
                      {s.name}
                      {s.custom && <span className="text-[9px] font-normal text-gold">{s.source === "extracted" ? "from image" : s.source === "dna" ? "DNA" : "yours"}</span>}
                    </div>
                    <p className="line-clamp-2 text-[11px] leading-snug text-mute">{s.description}</p>
                  </div>
                </button>
                <button type="button" className={cx("absolute left-1 top-0.5 text-sm", s.favorite ? "text-gold" : "text-mute/70 hover:text-gold")} onClick={() => onFavorite(s)} aria-label={s.favorite ? `Unfavorite ${s.name}` : `Favorite ${s.name}`} aria-pressed={s.favorite}>
                  {s.favorite ? "★" : "☆"}
                </button>
                <button type="button" className="absolute bottom-1 right-1 hidden text-[10px] text-mute hover:text-gold group-hover:block" onClick={() => setPreviewStyle(s)}>
                  more
                </button>
              </div>
            );
          })}
        </div>
      )}
      {preview && (
        <div className="rounded-md border border-gold/50 bg-panel p-2 text-xs" data-testid="style-detail">
          <div className="flex items-start gap-3">
            <StyleImage style={preview} className="h-20 w-28 shrink-0 rounded" />
            <div className="min-w-0 space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-text">{preview.name}</span>
                <button type="button" className="text-mute hover:text-gold" onClick={() => setPreviewStyle(null)}>
                  Close
                </button>
              </div>
              <p className="text-mute">{preview.description}</p>
              <p>
                <span className="text-text">Brings:</span> <span className="text-mute">{preview.strengths.join(", ")}</span>
              </p>
              {(preview.pairs_with ?? []).length > 0 && (
                <p>
                  <span className="text-text">Pairs well with:</span> <span className="text-mute">{(preview.pairs_with ?? []).map((k) => styles.find((s) => s.key === k)?.name ?? k).join(", ")}</span>
                </p>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function Presets({ blend, onLoad }: { blend: Blend; onLoad: (b: Blend) => void }) {
  const { operator } = useOperator();
  const presets = useData(listPresets, []);
  const act = useAction();
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const list = presets.data ?? [];
  const sameName = list.find((p) => p.name.toLowerCase() === name.trim().toLowerCase());
  return (
    <span className="flex flex-wrap items-center gap-2">
      {list.length > 0 && (
        <select
          className={`${input} text-xs`}
          aria-label="Load a style preset"
          value=""
          onChange={(e) => {
            const p = list.find((x) => x.id === e.target.value);
            if (p) onLoad(asBlend(p.blend));
          }}
          data-testid="style-preset-select"
        >
          <option value="">Load a preset…</option>
          {list.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
              {p.origin === "dna" ? " (DNA)" : ""} · {p.short}
            </option>
          ))}
        </select>
      )}
      {!isEmpty(blend) &&
        (saving ? (
          <span className="flex items-center gap-1">
            <input className={`${input} w-40 text-xs`} placeholder="Preset name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} aria-label="Preset name" autoFocus />
            <Button
              small
              disabled={!name.trim() || !operator || act.busy}
              onClick={() =>
                void act
                  .run(async () => {
                    // Updating keeps the preset's other settings (scope, references, notes).
                    const keep = sameName
                      ? {
                          description: sameName.description,
                          intensities: sameName.intensities,
                          guidelines: sameName.guidelines,
                          cover_artwork_id: sameName.cover_artwork_id,
                          reference_asset_ids: sameName.reference_asset_ids,
                          scope: sameName.scope,
                          scope_id: sameName.scope_id,
                        }
                      : {};
                    await savePreset({ ...keep, actor: operator, name: name.trim(), blend }, sameName?.id);
                    await presets.reload();
                  })
                  .then((ok) => {
                    if (ok) {
                      setSaving(false);
                      setName("");
                    }
                  })
              }
            >
              {sameName ? "Update preset" : "Save"}
            </Button>
            {sameName && (
              <button type="button" className="text-[11px] text-mute hover:text-bad" onClick={() => void act.run(async () => (await archivePreset(sameName.id, operator), presets.reload()))}>
                Archive
              </button>
            )}
            <button type="button" className="text-xs text-mute hover:text-gold" onClick={() => setSaving(false)}>
              Cancel
            </button>
          </span>
        ) : (
          <Button small tone="ghost" onClick={() => setSaving(true)}>
            Save as preset
          </Button>
        ))}
      {act.error && <span className="text-xs text-bad">{act.error}</span>}
    </span>
  );
}

function Advanced({
  blend,
  onChange,
  onLibraryChanged,
  projectId,
  missingThumbnails,
}: {
  blend: Blend;
  onChange: (b: Blend) => void;
  onLibraryChanged: () => void;
  projectId: string | null;
  missingThumbnails: number;
}) {
  const { operator } = useOperator();
  const [open, setOpen] = useState(false);
  const act = useAction();
  const [name, setName] = useState("");
  const [words, setWords] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [extractAsset, setExtractAsset] = useState<string | null>(null);
  const [extractJob, setExtractJob] = useState<string | null>(null);
  const [found, setFound] = useState<Extraction | null>(null);
  const [thumbJob, setThumbJob] = useState<string | null>(null);

  // Follow the image-reading job until it ends, then show what it found.
  useEffect(() => {
    if (!extractJob || !extractAsset) return;
    const t = setInterval(() => {
      void get<Job[]>("/jobs").then(async (jobs) => {
        const j = jobs.find((x) => x.id === extractJob);
        if (!j || j.state === "running") return;
        clearInterval(t);
        setExtractJob(null);
        if (j.state !== "finished") {
          act.setError(`Reading the image did not finish (${j.state}). ${j.log_tail.slice(-1)[0] ?? ""}`.trim());
          return;
        }
        const got = await extractions(extractAsset);
        setFound(got[0] ?? null);
        onLibraryChanged();
      });
    }, 3000);
    return () => clearInterval(t);
  }, [extractJob, extractAsset]);

  useEffect(() => {
    if (!thumbJob) return;
    const t = setInterval(() => {
      void get<Job[]>("/jobs").then((jobs) => {
        const j = jobs.find((x) => x.id === thumbJob);
        if (!j || j.state === "running") return;
        clearInterval(t);
        setThumbJob(null);
        setNote(j.state === "finished" ? "Sample images made." : `Sample images: ${j.state}. ${j.log_tail.slice(-1)[0] ?? ""}`);
        onLibraryChanged();
      });
    }, 5000);
    return () => clearInterval(t);
  }, [thumbJob]);

  const upload = (file: File) =>
    act.run(async () => {
      setFound(null);
      const data = await new Promise<string>((resolve, reject) => {
        const r = new FileReader();
        r.onload = () => resolve(String(r.result).split(",", 2)[1] ?? "");
        r.onerror = () => reject(new Error("could not read the file"));
        r.readAsDataURL(file);
      });
      const up = await send<{ id: string; image: string }>("POST", "/creative-directions/reference-uploads", { actor: operator, filename: file.name, data_base64: data });
      const assetId = up.image || up.id;
      if (!assetId) throw new Error("the upload did not return an image");
      setExtractAsset(assetId);
      const job = await extractStyles(assetId, operator);
      setExtractJob(job.id);
    });

  return (
    <div className="rounded-md border border-line" data-testid="style-advanced">
      <button type="button" className="w-full px-3 py-1.5 text-left text-xs text-gold hover:underline" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? "▾" : "▸"} More: styles from an image, your own styles, sample images, remember
      </button>
      {open && (
        <div className="space-y-3 border-t border-line p-3 text-xs">
          <section className="space-y-1">
            <div className="font-semibold text-text">Find the styles in an image</div>
            <p className="text-mute">Upload a picture you like. The image model names its styles (one image-reading call on the ChatGPT plan); new looks are added to your library.</p>
            <input type="file" accept="image/png,image/jpeg,image/webp" disabled={!operator || act.busy || !!extractJob} onChange={(e) => e.target.files?.[0] && void upload(e.target.files[0])} aria-label="Upload an image to read its styles" />
            {extractJob && <p className="text-mute">Reading the image… this takes about a minute.</p>}
            {found && (
              <div className="space-y-1 rounded border border-line bg-panel p-2" data-testid="style-extraction">
                <p className="text-text">{found.summary}</p>
                <p className="text-mute">{found.preview.short}</p>
                {found.new_styles.length > 0 && <p className="text-mute">Added to your library: {found.new_styles.join(", ")}</p>}
                <div className="flex gap-2">
                  <Button small onClick={() => onChange(asBlend(found.blend))}>
                    Use these styles
                  </Button>
                  <Button
                    small
                    tone="ghost"
                    onClick={() => {
                      let b = blend;
                      const left: string[] = [];
                      for (const p of asBlend(found.blend).picks ?? []) {
                        if (hasPick(b, p.key)) continue;
                        if ((b.picks ?? []).length >= MAX_PICKS) left.push(p.key);
                        else b = { ...b, picks: [...(b.picks ?? []), { ...p, influence: Math.min(p.influence, 50) }] };
                      }
                      onChange(b);
                      setNote(left.length ? `Added what fits; ${left.length} not added (at most ${MAX_PICKS} styles).` : "Added to your styles.");
                    }}
                  >
                    Add to mine
                  </Button>
                </div>
              </div>
            )}
          </section>

          <section className="space-y-1">
            <div className="font-semibold text-text">Add your own style</div>
            <p className="text-mute">Describe it in plain words, for example “faded 90s gas station signage, chunky outlines, sun-bleached reds”.</p>
            <div className="flex flex-wrap gap-2">
              <input className={`${input} w-48`} placeholder="Name" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} aria-label="Style name" />
              <input className={`${input} min-w-[14rem] flex-1`} placeholder="What it looks like" value={words} maxLength={400} onChange={(e) => setWords(e.target.value)} aria-label="Style description" />
              <Button
                small
                disabled={!name.trim() || words.trim().length < 8 || !operator || act.busy}
                onClick={() =>
                  void act
                    .run(async () => {
                      const s = await addCustom(name.trim(), words.trim(), operator);
                      onLibraryChanged();
                      onChange(togglePick(blend, s.key));
                      setNote(`Added “${s.name}” (${s.category}) and chose it.`);
                    })
                    .then((ok) => {
                      if (ok) {
                        setName("");
                        setWords("");
                      }
                    })
                }
              >
                Add style
              </Button>
            </div>
          </section>

          <section className="space-y-1">
            <div className="font-semibold text-text">Sample images</div>
            <p className="text-mute">
              {missingThumbnails > 0 ? `${missingThumbnails} styles still show drawn swatches.` : "Every style has a sample image."} Making samples uses one image call per style on the ChatGPT plan.
            </p>
            {missingThumbnails > 0 && (
              <Button
                small
                disabled={!operator || act.busy || !!thumbJob}
                onClick={() =>
                  void act.run(async () => {
                    const j = await makeThumbnails(operator, 6);
                    setThumbJob(j.id);
                    setNote("Making 6 sample images…");
                  })
                }
              >
                Make 6 sample images
              </Button>
            )}
          </section>

          {!isEmpty(blend) && (
            <section className="space-y-1">
              <div className="font-semibold text-text">Remember these styles</div>
              <div className="flex flex-wrap gap-2">
                <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void act.run(async () => (await remember("person", blend, operator), setNote("Kept as your default styles.")))}>
                  As my default
                </Button>
                {projectId && (
                  <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => void act.run(async () => (await remember("project", blend, operator, projectId), setNote("Kept for this project.")))}>
                    For this project
                  </Button>
                )}
              </div>
            </section>
          )}
          {note && <p className="text-ok">{note}</p>}
          <ErrorBox error={act.error} />
        </div>
      )}
    </div>
  );
}
