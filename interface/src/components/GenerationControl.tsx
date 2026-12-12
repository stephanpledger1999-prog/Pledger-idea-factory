"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { get, send, type AreaPick, type Capabilities, type GenConfig, type KeywordPick, type OutputType, type Preset, type Preview, type StartedRun, type TaxonomyView } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { AreaPicker, PickSummary, type Inherited, type Picks } from "@/components/AreaPicker";
import { Badge, Button, ErrorBox, cx, input } from "@/components/ui";
import { QUALITY_MODES } from "@/lib/quality";
import { EquipmentPreview, EquipmentSelectionEditor } from "@/components/EquipmentSelection";
import { KnowledgePicker, type KnowledgePicks } from "@/components/Critique";

// Equipment categories and types live in the same taxonomy (so exclusions inherit the same
// way) but are chosen in the Equipment section, not the creative area tree.
const EQUIPMENT_KINDS = new Set(["equipment_category", "equipment_type"]);

export const OUTPUT_TYPES: { value: OutputType; label: string; image?: boolean }[] = [
  { value: "ideas", label: "Text ideas" },
  { value: "artwork", label: "Standalone artwork", image: true },
  { value: "graphic_design", label: "Graphic designs", image: true },
  { value: "merch_design", label: "Merchandise designs", image: true },
  { value: "product_concepts", label: "Merchandise product concepts" },
  { value: "product_mockups", label: "Product mockups (pictures of a product)", image: true },
  { value: "apparel", label: "Apparel designs", image: true },
  { value: "headwear", label: "Headwear designs", image: true },
  { value: "fan_art", label: "Fan art (exploration only)", image: true },
  { value: "anime", label: "Anime-inspired art", image: true },
  { value: "characters", label: "Original characters", image: true },
  { value: "universes", label: "Fictional universes", image: true },
  { value: "brands", label: "Brand concepts" },
  { value: "brand_identities", label: "Visual brand identities", image: true },
  { value: "collections", label: "Product / apparel collections", image: true },
  { value: "business_opportunities", label: "Business opportunities" },
  { value: "customization", label: "Product customization ideas" },
  { value: "inventions", label: "New physical products (inventions)" },
  { value: "mixed", label: "Mixed (ideas, artwork, apparel)", image: true },
];

export const EXPLORATION: { value: NonNullable<GenConfig["exploration"]>; label: string; hint: string }[] = [
  { value: "unrestricted", label: "Unrestricted", hint: "The factory explores on its own; only exclusions apply." },
  { value: "focused", label: "Focused", hint: "Only the included areas." },
  { value: "hybrid", label: "Hybrid", hint: "Mostly the included areas, plus some open discovery." },
  { value: "cross_domain", label: "Cross-domain", hint: "Combine two or more included areas into one concept." },
  { value: "project", label: "Project-based", hint: "Build on a project's references and profile." },
  { value: "similarity", label: "Similarity-based", hint: "Close to chosen artwork or ideas." },
  { value: "experimental", label: "Experimental", hint: "Unusual directions; more creative risk." },
];

const DEFAULT: GenConfig = { output_types: ["ideas"], quantity: 6, exploration: "unrestricted" };

function picksFrom(cfg: GenConfig): Picks {
  return Object.fromEntries((cfg.areas ?? []).map((a) => [a.area, a.state]));
}

function Slider({ label, value, onChange, low, high }: { label: string; value: number; onChange: (v: number) => void; low: string; high: string }) {
  return (
    <label className="block text-xs text-mute">
      {label}: <span className="text-text">{value}</span>
      <input type="range" min={1} max={5} value={value} onChange={(e) => onChange(Number(e.target.value))} className="w-full accent-[#c9a54a]" />
      <span className="flex justify-between text-[10px]">
        <span>{low}</span>
        <span>{high}</span>
      </span>
    </label>
  );
}

function ListInput({ label, value, onChange, placeholder }: { label: string; value: string[]; onChange: (v: string[]) => void; placeholder: string }) {
  const [text, setText] = useState(value.join(", "));
  useEffect(() => setText(value.join(", ")), [value.join("|")]);
  return (
    <label className="block text-xs text-mute">
      {label}
      <input
        value={text}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => onChange(text.split(",").map((s) => s.trim()).filter(Boolean).slice(0, 8))}
        placeholder={placeholder}
        className={`${input} mt-0.5 w-full`}
      />
    </label>
  );
}

/**
 * The Generation Control Center. Simple by default (what to make, how many, how free);
 * everything else under "Advanced". Every setting is checked on the server before a run
 * is recorded, and the preview shows exactly what the run would do, including inherited
 * exclusions and conflicts, before anything is generated.
 */
export function GenerationControl({
  initial,
  action,
  title,
  context,
  onStarted,
  compact,
}: {
  initial?: GenConfig;
  action?: string | null;
  title?: string;
  context?: React.ReactNode;
  onStarted?: (r: StartedRun) => void;
  compact?: boolean;
}) {
  const { operator } = useOperator();
  const [cfg, setCfg] = useState<GenConfig>({ ...DEFAULT, ...initial });
  const [advanced, setAdvanced] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [presetId, setPresetId] = useState<string>("");
  const [presetName, setPresetName] = useState("");
  const [kw, setKw] = useState("");
  const [result, setResult] = useState<StartedRun | null>(null);
  const taxonomy = useData(() => get<TaxonomyView>("/taxonomy"), []);
  const presets = useData(() => get<Preset[]>("/presets"), []);
  const caps = useData(() => get<Capabilities>("/generation/capabilities"), []);
  const act = useAction();
  const areas = (taxonomy.data?.areas ?? []).filter((a) => !EQUIPMENT_KINDS.has(a.kind) && a.slug !== "equipment");
  const picks = picksFrom(cfg);
  const update = (patch: GenConfig) => setCfg((c) => ({ ...c, ...patch }));
  const key = JSON.stringify([cfg, presetId, action]);

  useEffect(() => {
    const t = setTimeout(() => {
      send<Preview>("POST", "/generation/preview", { config: cfg, preset_id: presetId || null, action: action ?? null })
        .then((p) => {
          setPreview(p);
          setPreviewError(null);
        })
        .catch((e: Error) => {
          setPreview(null);
          setPreviewError(e.message);
        });
    }, 350);
    return () => clearTimeout(t);
  }, [key]);

  const inherited: Inherited = useMemo(() => {
    const out: Inherited = {};
    for (const [slug, sources] of Object.entries((preview?.effective.excluded ?? {}) as Record<string, { via: string; scope: string; strength: string }[]>)) {
      const others = sources.filter((s) => !(s.scope === "run" && s.via === slug));
      if (others.length) out[slug] = others.map((s) => ({ via: s.via, scope: s.scope, strength: s.strength }));
    }
    return out;
  }, [preview]);

  const setPicks = (next: Picks) => {
    const old = new Map((cfg.areas ?? []).map((a) => [a.area, a]));
    const areasOut: AreaPick[] = Object.entries(next).map(([area, state]) => {
      const prev = old.get(area);
      return { area, state, strength: prev?.strength ?? "strict", weight: prev?.weight ?? 1, exception: prev?.exception ?? false } as AreaPick;
    });
    update({ areas: areasOut });
  };
  const patchArea = (area: string, patch: Partial<AreaPick>) => update({ areas: (cfg.areas ?? []).map((a) => (a.area === area ? { ...a, ...patch } : a)) });
  const types = cfg.output_types ?? ["ideas"];
  const toggleType = (t: OutputType) => {
    const next = types.includes(t) ? types.filter((x) => x !== t) : [...types, t];
    update({ output_types: next.length ? next : ["ideas"] });
  };
  const images = types.some((t) => OUTPUT_TYPES.find((o) => o.value === t)?.image) || action === "develop_brand";
  const keywords = cfg.keywords ?? [];

  const loadPreset = (id: string) => {
    setPresetId(id);
    const p = presets.data?.find((x) => x.id === id);
    if (p) {
      setCfg({ ...DEFAULT, ...(p.config as GenConfig), project_id: cfg.project_id ?? (p.config as GenConfig).project_id });
      setPresetName(p.name);
    }
  };
  const savePreset = () =>
    act.run(async () => {
      await send("POST", "/presets", { actor: operator, name: presetName.trim(), config: cfg, action: action ?? null });
      await presets.reload();
    });
  const start = () =>
    act.run(async () => {
      const r = await send<StartedRun>("POST", "/generation/runs", { actor: operator, config: cfg, preset_id: presetId || null, action: action ?? null });
      setResult(r);
      onStarted?.(r);
    });

  const blocked = preview?.blocked ?? false;
  return (
    <div className="space-y-3 text-sm" data-testid="generation-control">
      {title && <div className="text-[11px] uppercase tracking-[0.14em] text-gold">{title}</div>}
      {context}
      <div className="flex flex-wrap items-center gap-2">
        <select value={presetId} onChange={(e) => loadPreset(e.target.value)} className={input} aria-label="Preset">
          <option value="">No preset</option>
          {presets.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
              {p.schedule_enabled ? ` (${p.schedule})` : ""}
            </option>
          ))}
        </select>
        {action && <Badge tone="gold">{caps.data?.actions[action] ?? action}</Badge>}
      </div>

      <fieldset>
        <legend className="text-xs text-mute">What to make</legend>
        <div className="mt-1 flex flex-wrap gap-1">
          {OUTPUT_TYPES.map((o) => (
            <button
              key={o.value}
              type="button"
              onClick={() => toggleType(o.value)}
              aria-pressed={types.includes(o.value)}
              className={cx("rounded border px-2 py-0.5 text-xs", types.includes(o.value) ? "border-gold bg-gold/10 text-gold" : "border-line text-mute hover:border-gold/50")}
            >
              {o.label}
            </button>
          ))}
        </div>
      </fieldset>

      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs text-mute">
          How many
          <input type="number" min={1} max={40} value={cfg.quantity ?? 6} onChange={(e) => update({ quantity: Math.max(1, Math.min(40, Number(e.target.value) || 1)) })} className={`${input} ml-1 w-16`} aria-label="Quantity" />
        </label>
        <label className="text-xs text-mute">
          Exploration
          <select value={cfg.exploration ?? "unrestricted"} onChange={(e) => update({ exploration: e.target.value as GenConfig["exploration"] })} className={`${input} ml-1`} aria-label="Exploration mode">
            {EXPLORATION.filter((x) => x.value !== "project" || cfg.project_id).map((x) => (
              <option key={x.value} value={x.value}>
                {x.label}
              </option>
            ))}
          </select>
        </label>
        <span className="text-[11px] text-mute">{EXPLORATION.find((x) => x.value === cfg.exploration)?.hint}</span>
      </div>
      {images && (
        <div className="flex flex-wrap items-end gap-3" data-testid="quality-mode">
          <label className="text-xs text-mute">
            Quality
            <select
              value={cfg.direct_image ? "quick" : (cfg.quality_mode ?? "balanced")}
              onChange={(e) => update({ quality_mode: e.target.value as GenConfig["quality_mode"], direct_image: false })}
              className={`${input} ml-1`}
              aria-label="Quality mode"
              disabled={cfg.direct_image ?? false}
            >
              {QUALITY_MODES.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1 text-xs text-mute" title="Skip the written ideas and the review; draw images right away">
            <input type="checkbox" checked={cfg.direct_image ?? false} onChange={(e) => update({ direct_image: e.target.checked })} />
            Straight to images
          </label>
          <label className="flex items-center gap-1 text-xs text-mute" title="Steer about two thirds of the ideas with your likes and dislikes; the rest explore freely">
            <input type="checkbox" checked={cfg.use_taste ?? true} onChange={(e) => update({ use_taste: e.target.checked })} />
            Use my Creative DNA
          </label>
          <span className="text-[11px] text-mute">{QUALITY_MODES.find((m) => m.value === (cfg.direct_image ? "quick" : (cfg.quality_mode ?? "balanced")))?.hint}</span>
        </div>
      )}
      <textarea
        value={cfg.direction ?? ""}
        onChange={(e) => update({ direction: e.target.value })}
        maxLength={1500}
        rows={compact ? 2 : 3}
        placeholder="Direction (optional): anything you want, in your own words"
        className={`${input} w-full`}
      />

      <div className="rounded-md border border-line p-2">
        <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs text-gold">Creative areas</span>
          <PickSummary picks={picks} areas={areas} />
        </div>
        <AreaPicker areas={areas} picks={picks} onChange={setPicks} inherited={inherited} height={compact ? "max-h-48" : "max-h-72"} />
        {(cfg.areas ?? []).length > 0 && (
          <table className="mt-2 w-full text-xs">
            <tbody>
              {(cfg.areas ?? []).map((a) => (
                <tr key={a.area} className="border-t border-line/40">
                  <td className={cx("py-1", a.state === "include" ? "text-ok" : "text-bad")}>
                    {a.state === "include" ? "✓" : "✕"} {areas.find((x) => x.slug === a.area)?.name ?? a.area}
                  </td>
                  <td className="py-1 text-right">
                    {a.state === "include" ? (
                      <label className="text-mute">
                        weight{" "}
                        <input type="number" min={0.1} max={10} step={0.5} value={a.weight ?? 1} onChange={(e) => patchArea(a.area, { weight: Number(e.target.value) || 1 })} className={`${input} w-16 py-0.5`} />
                        <label className="ml-2" title="Deliberately include this even though a parent area of it is excluded (only beats exclusions at the same or a lower level)">
                          <input type="checkbox" checked={a.exception ?? false} onChange={(e) => patchArea(a.area, { exception: e.target.checked })} /> exception
                        </label>
                      </label>
                    ) : (
                      <select value={a.strength ?? "strict"} onChange={(e) => patchArea(a.area, { strength: e.target.value as AreaPick["strength"] })} className={`${input} py-0.5`}>
                        <option value="strict">strict (never)</option>
                        <option value="soft">soft (avoid as main theme)</option>
                      </select>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <input value={kw} onChange={(e) => setKw(e.target.value)} placeholder="Custom keyword, e.g. skulls" maxLength={80} className={`${input} w-48`} aria-label="Keyword" />
          <Button small disabled={kw.trim().length < 2} onClick={() => { update({ keywords: [...keywords, { keyword: kw.trim(), state: "exclude", strength: "strict" } as KeywordPick] }); setKw(""); }}>
            Exclude keyword
          </Button>
          <Button small disabled={kw.trim().length < 2} onClick={() => { update({ keywords: [...keywords, { keyword: kw.trim(), state: "include", strength: "strict" } as KeywordPick] }); setKw(""); }}>
            Include keyword
          </Button>
          {keywords.map((k, i) => (
            <span key={i} className={cx("rounded border px-1.5 py-0.5 text-[11px]", k.state === "include" ? "border-ok/50 text-ok" : "border-bad/50 text-bad")}>
              {k.state === "include" ? "+" : "−"} {k.keyword}
              {k.state === "exclude" && (
                <button type="button" className="ml-1 text-mute" onClick={() => update({ keywords: keywords.map((x, j) => (j === i ? { ...x, strength: x.strength === "soft" ? "strict" : "soft" } : x)) })}>
                  ({k.strength ?? "strict"})
                </button>
              )}
              <button type="button" className="ml-1 text-mute hover:text-bad" aria-label={`Remove ${k.keyword}`} onClick={() => update({ keywords: keywords.filter((_, j) => j !== i) })}>
                ×
              </button>
            </span>
          ))}
        </div>
        <p className="mt-1 text-[11px] text-mute">
          Global, project, mode and brand exclusions always apply on top of these, and a global exclusion beats any inclusion here.{" "}
          <Link href="/exclusions" className="text-gold hover:underline">
            Manage exclusions
          </Link>
        </p>
      </div>

      <div className="rounded-md border border-line p-2">
        <div className="mb-1 text-xs text-gold">Equipment</div>
        <EquipmentSelectionEditor value={cfg.equipment} onChange={(v) => update({ equipment: v })} compact={compact} />
      </div>

      <button type="button" className="text-xs text-gold hover:underline" onClick={() => setAdvanced(!advanced)} aria-expanded={advanced}>
        {advanced ? "▾ Hide advanced settings" : "▸ Advanced settings"}
      </button>
      {advanced && (
        <div className="grid gap-3 rounded-md border border-line p-3 md:grid-cols-2" data-testid="advanced">
          <div className="text-xs text-mute md:col-span-2">
            Art direction from the knowledge library
            <KnowledgePicker
              value={cfg.art_knowledge ? { pin: cfg.art_knowledge.pin ?? [], avoid: cfg.art_knowledge.avoid ?? [] } : null}
              onChange={(v: KnowledgePicks | null) => update({ art_knowledge: v })}
            />
          </div>
          <label className="text-xs text-mute">
            Distribution across areas
            <select value={cfg.distribution ?? "independent"} onChange={(e) => update({ distribution: e.target.value as GenConfig["distribution"] })} className={`${input} mt-0.5 w-full`}>
              <option value="independent">Spread across areas (by weight)</option>
              <option value="combine">Combine areas in each output</option>
            </select>
          </label>
          <label className="text-xs text-mute">
            Variation or new concept
            <select value={cfg.novelty ?? "new_concept"} onChange={(e) => update({ novelty: e.target.value as GenConfig["novelty"] })} className={`${input} mt-0.5 w-full`}>
              <option value="new_concept">New concepts (not copies of references)</option>
              <option value="variation">Variations of the references</option>
              <option value="combination">Combine the references</option>
            </select>
          </label>
          <Slider label="Creative freedom" value={cfg.creative_freedom ?? 3} onChange={(v) => update({ creative_freedom: v })} low="follow closely" high="free" />
          <Slider label="Originality" value={cfg.originality ?? 3} onChange={(v) => update({ originality: v })} low="familiar" high="surprising" />
          <Slider label="Similarity to references" value={cfg.similarity ?? 2} onChange={(v) => update({ similarity: v })} low="loose" high="close" />
          <label className="text-xs text-mute">
            Aspect (asked in words; the image tool may not follow)
            <select value={cfg.aspect ?? "auto"} onChange={(e) => update({ aspect: e.target.value as GenConfig["aspect"] })} className={`${input} mt-0.5 w-full`}>
              {["auto", "square", "portrait", "landscape"].map((a) => (
                <option key={a}>{a}</option>
              ))}
            </select>
          </label>
          <ListInput label="Styles" value={cfg.styles ?? []} onChange={(v) => update({ styles: v })} placeholder="linocut, bold ink" />
          <ListInput label="Subjects" value={cfg.subjects ?? []} onChange={(v) => update({ subjects: v })} placeholder="lighthouse, wolves" />
          <ListInput label="Palette" value={cfg.palette ?? []} onChange={(v) => update({ palette: v })} placeholder="black, charcoal, gold" />
          <label className="text-xs text-mute">
            Mood
            <input value={cfg.mood ?? ""} onChange={(e) => update({ mood: e.target.value })} maxLength={80} className={`${input} mt-0.5 w-full`} />
          </label>
          <label className="text-xs text-mute">
            Reasoning model (Claude Code)
            <input value={cfg.reasoning_model ?? ""} onChange={(e) => update({ reasoning_model: e.target.value.trim() || null })} placeholder="route default" className={`${input} mt-0.5 w-full`} />
          </label>
          <label className="text-xs text-mute">
            Reasoning effort
            <select value={cfg.reasoning_effort ?? ""} onChange={(e) => update({ reasoning_effort: (e.target.value || null) as GenConfig["reasoning_effort"] })} className={`${input} mt-0.5 w-full`}>
              <option value="">route default</option>
              {["low", "medium", "high", "xhigh", "max"].map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
          <label className="text-xs text-mute">
            Image check against exclusions
            <select value={cfg.visual_check ?? "auto"} onChange={(e) => update({ visual_check: e.target.value as GenConfig["visual_check"] })} className={`${input} mt-0.5 w-full`}>
              <option value="auto">when there are strict exclusions</option>
              <option value="on">always</option>
              <option value="off">off (text checks only)</option>
            </select>
          </label>
          <label className="text-xs text-mute">
            Retries after an excluded result
            <input type="number" min={0} max={3} value={cfg.max_regenerations ?? 1} onChange={(e) => update({ max_regenerations: Math.max(0, Math.min(3, Number(e.target.value) || 0)) })} className={`${input} mt-0.5 w-full`} />
          </label>
          <label className="text-xs text-mute">
            Most AI calls this run may make
            <input type="number" min={1} max={200} value={cfg.max_external_calls ?? 40} onChange={(e) => update({ max_external_calls: Math.max(1, Math.min(200, Number(e.target.value) || 40)) })} className={`${input} mt-0.5 w-full`} />
          </label>
          {cfg.project_id && (
            <label className="text-xs text-mute">
              Results go
              <select value={cfg.project_assignment ?? "project_default"} onChange={(e) => update({ project_assignment: e.target.value as GenConfig["project_assignment"] })} className={`${input} mt-0.5 w-full`}>
                <option value="project_default">as the project is set (straight in or review queue)</option>
                <option value="auto">straight into the project</option>
                <option value="review">into the project&apos;s review queue</option>
                <option value="none">not into the project</option>
              </select>
            </label>
          )}
          <label className="flex items-center gap-1 text-xs text-mute">
            <input type="checkbox" checked={cfg.auto_categorize ?? true} onChange={(e) => update({ auto_categorize: e.target.checked })} /> file results into creative areas automatically
          </label>
          {caps.data && (
            <details className="text-[11px] text-mute md:col-span-2">
              <summary className="cursor-pointer text-gold">What the providers actually support</summary>
              <ul className="mt-1 space-y-0.5">
                {caps.data.parameters.map((p) => (
                  <li key={p.parameter}>
                    <Badge tone={p.supported === "yes" ? "ok" : p.supported === "partial" ? "warn" : "bad"}>{p.supported}</Badge> <span className="text-text">{p.parameter}</span>: {p.how}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      {action === "develop_brand" && <BrandOptions cfg={cfg} update={update} />}

      <div className="rounded-md border border-line bg-ink/40 p-2 text-xs" data-testid="preview">
        <ErrorBox error={previewError} />
        {preview && (
          <>
            {preview.conflicts.length > 0 && (
              <ul className="mb-2 space-y-1" data-testid="conflicts">
                {preview.conflicts.map((c, i) => (
                  <li key={i} className={cx("rounded border px-2 py-1", c.kind === "unsatisfiable" || c.kind === "equipment_unsatisfiable" ? "border-bad/60 text-bad" : "border-warn/60 text-warn")}>
                    ⚠ {String(c.message ?? c.kind)}
                  </li>
                ))}
              </ul>
            )}
            <div className="text-mute">
              Plan:{" "}
              {preview.plan.length === 0
                ? "nothing"
                : preview.plan
                    .map((s) => `${s.count} ${String(s.output_type).replaceAll("_", " ")}${(s.areas as string[]).length ? ` in ${(s.areas as string[]).join(" + ")}` : s.discovery ? " (open discovery)" : ""}`)
                    .join("; ")}
              {" · "}about {preview.estimated_calls} AI calls at most
            </div>
            {(preview.effective.excluded_roots as { area: string; strength: string; scope: string }[]).length > 0 && (
              <div className="mt-1 text-mute">
                Excluded:{" "}
                {(preview.effective.excluded_roots as { area: string; strength: string; scope: string }[])
                  .map((r) => `${(preview.effective.names as Record<string, string>)?.[r.area] ?? r.area} (${r.scope}, ${r.strength})`)
                  .join(", ")}
              </div>
            )}
            <EquipmentPreview eq={preview.equipment} />
            <details className="mt-1">
              <summary className="cursor-pointer text-gold">Direction the model will get</summary>
              <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap text-[11px]">{preview.direction_preview}</pre>
            </details>
          </>
        )}
      </div>

      <ErrorBox error={act.error} />
      <div className="flex flex-wrap items-center gap-2">
        <Button tone="gold" disabled={!operator || act.busy || blocked || !preview} onClick={() => void start()}>
          {blocked ? "Blocked by conflicts" : "Start run"}
        </Button>
        <input value={presetName} onChange={(e) => setPresetName(e.target.value)} placeholder="Preset name" maxLength={80} className={`${input} w-48`} aria-label="Preset name" />
        <Button small disabled={!operator || act.busy || presetName.trim().length < 2} onClick={() => void savePreset()}>
          Save as preset
        </Button>
        <span className="text-[11px] text-mute">{images ? "Uses your Claude and ChatGPT plans." : "Uses your Claude plan."} Never a paid API. Emergency stop ends it at once.</span>
      </div>
      {result && (
        <p className={cx("text-xs", result.job ? "text-ok" : "text-warn")} data-testid="run-result">
          {result.message}{" "}
          <Link href={`/generate?run=${result.run.id}`} className="text-gold hover:underline">
            Open the run
          </Link>
        </p>
      )}
    </div>
  );
}

function BrandOptions({ cfg, update }: { cfg: GenConfig; update: (p: GenConfig) => void }) {
  const o: Partial<NonNullable<GenConfig["brand_options"]>> = cfg.brand_options ?? {};
  const set = (patch: Record<string, unknown>) => update({ brand_options: { ...o, ...patch } as GenConfig["brand_options"] });
  return (
    <div className="grid gap-2 rounded-md border border-gold/40 p-3 text-xs text-mute md:grid-cols-2" data-testid="brand-options">
      <div className="md:col-span-2 text-[11px] uppercase tracking-[0.14em] text-gold">Develop into a brand</div>
      <label>
        Brand name
        <select value={o.name_mode ?? "either"} onChange={(e) => set({ name_mode: e.target.value })} className={`${input} mt-0.5 w-full`}>
          <option value="source">Use the artwork&apos;s name</option>
          <option value="alternatives">Generate new names</option>
          <option value="either">Either: keep it if it works, with alternatives</option>
        </select>
      </label>
      <label>
        Identity
        <select value={o.identity ?? "preserve"} onChange={(e) => set({ identity: e.target.value })} className={`${input} mt-0.5 w-full`}>
          <option value="preserve">Preserve the artwork&apos;s identity</option>
          <option value="explore">Explore alternative directions</option>
        </select>
      </label>
      <label>
        The artwork is
        <select value={o.artwork_role ?? "signature"} onChange={(e) => set({ artwork_role: e.target.value })} className={`${input} mt-0.5 w-full`}>
          <option value="signature">the brand&apos;s signature design</option>
          <option value="inspiration">inspiration only</option>
        </select>
      </label>
      <label>
        Competing brand concepts
        <input type="number" min={1} max={3} value={o.concepts ?? 1} onChange={(e) => set({ concepts: Math.max(1, Math.min(3, Number(e.target.value) || 1)) })} className={`${input} mt-0.5 w-full`} />
      </label>
      <label>
        Related original artwork
        <input type="number" min={0} max={6} value={o.follow_up_art ?? 2} onChange={(e) => set({ follow_up_art: Math.max(0, Math.min(6, Number(e.target.value) || 0)) })} className={`${input} mt-0.5 w-full`} />
      </label>
      <label>
        Clothing and headwear collection pieces
        <input type="number" min={0} max={6} value={o.follow_up_collection ?? 3} onChange={(e) => set({ follow_up_collection: Math.max(0, Math.min(6, Number(e.target.value) || 0)) })} className={`${input} mt-0.5 w-full`} />
      </label>
      <label>
        Product and business ideas
        <input type="number" min={0} max={12} value={o.follow_up_ideas ?? 4} onChange={(e) => set({ follow_up_ideas: Math.max(0, Math.min(12, Number(e.target.value) || 0)) })} className={`${input} mt-0.5 w-full`} />
      </label>
      <p className="md:col-span-2 text-[11px]">
        Names and slogans get a preliminary screening (known brands and existing names), which is not legal clearance. Nothing is registered, bought or published, and nothing
        is cleared for commercial use. The source artwork is never changed.
      </p>
    </div>
  );
}
