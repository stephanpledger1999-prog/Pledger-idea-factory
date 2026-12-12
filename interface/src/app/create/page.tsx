"use client";

import Link from "next/link";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { get, send, type AreaPick, type GenConfig, type OutputType, type Preset, type Preview, type ProjectSummary, type StartedRun, type TaxonomyView } from "@/lib/api";
import type { EquipmentSelection, Overview } from "@/lib/equipment";
import { OWNERSHIP_LABEL } from "@/lib/equipment";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { AreaPicker, PickSummary, type Inherited, type Picks } from "@/components/AreaPicker";
import { EquipmentSelectionEditor } from "@/components/EquipmentSelection";
import { Button, Card, ErrorBox, Loading, PageHeader, cx, input } from "@/components/ui";
import { QUALITY_MODES } from "@/lib/quality";
import { DirectionStudio, type StudioUrl } from "@/components/DirectionCreate";

type Make = "artwork" | "product" | "collection" | "business";

const CHOICES: { key: Make; title: string; body: string; placeholder: string; noun: string }[] = [
  {
    key: "artwork",
    title: "Artwork",
    body: "Original art on its own: illustrations, lettering, graphics.",
    placeholder: "For example: a bold gym graphic of a lifter with a bending barbell, black and gold",
    noun: "artwork",
  },
  {
    key: "product",
    title: "A product design",
    body: "Designs for tees, hats and other products, or written product ideas.",
    placeholder: "For example: funny tees for powerlifters, or engraved gifts for coffee lovers",
    noun: "product designs",
  },
  {
    key: "collection",
    title: "A collection",
    body: "A set of pieces that belong together, like a clothing drop.",
    placeholder: "For example: a five-piece church youth camp collection, navy and gold",
    noun: "collection pieces",
  },
  {
    key: "business",
    title: "A business idea",
    body: "Sellable product lines: who buys, what to make and on which machine.",
    placeholder: "For example: things we could sell at local markets this spring",
    noun: "business ideas",
  },
];

const PRODUCT_KINDS: { key: "apparel" | "headwear" | "other"; label: string }[] = [
  { key: "apparel", label: "Tees and clothing" },
  { key: "headwear", label: "Hats" },
  { key: "other", label: "Other products" },
];

const EQUIPMENT_KINDS = new Set(["equipment_category", "equipment_type"]);

/** What the run makes, from the plain choices on screen. */
function outputsFor(make: Make, productKinds: string[], pictures: boolean, mockups = false): OutputType[] {
  if (make === "artwork") return ["artwork"];
  if (make === "collection") return ["collections"];
  if (make === "business") return ["business_opportunities"];
  if (!pictures) return ["product_concepts"];
  const out: OutputType[] = [];
  if (productKinds.includes("apparel")) out.push("apparel");
  if (productKinds.includes("headwear")) out.push("headwear");
  // Other products get a design made for them; a picture of the product is separate.
  if (productKinds.includes("other")) out.push("merch_design");
  if (mockups) out.push("product_mockups");
  return out.length ? out : ["apparel"];
}

function Slider({ label, value, onChange, low, high }: { label: string; value: number; onChange: (v: number) => void; low: string; high: string }) {
  return (
    <label className="block text-xs text-mute">
      {label}
      <input type="range" min={1} max={5} value={value} onChange={(e) => onChange(Number(e.target.value))} className="w-full accent-[#c9a54a]" />
      <span className="flex justify-between text-[10px]">
        <span>{low}</span>
        <span>{high}</span>
      </span>
    </label>
  );
}

/** What is already in effect for this run, in plain words, shown beside Generate. */
function InEffect({ preview, project, preset, equipmentName }: { preview: Preview | null; project: string | null; preset: string | null; equipmentName: string | null }) {
  const lines: string[] = [];
  if (preset) lines.push(`Using your saved preset “${preset}”.`);
  if (project) lines.push(`Results go into the project “${project}”, and its rules apply.`);
  if (preview) {
    const names = (preview.effective.names ?? {}) as Record<string, string>;
    const roots = (preview.effective.excluded_roots ?? []) as { area: string; strength: string; scope: string }[];
    const by = (scope: string) => roots.filter((r) => r.scope === scope).map((r) => names[r.area] ?? r.area);
    const scopes: [string, string][] = [
      ["global", "Always avoided (your global exclusions)"],
      ["project", "Avoided by the project's rules"],
      ["brand", "Avoided by the brand's rules"],
      ["mode", "Avoided in this kind of work"],
      ["run", "Avoided for this run"],
    ];
    for (const [scope, label] of scopes) {
      const xs = by(scope);
      if (xs.length) lines.push(`${label}: ${xs.slice(0, 6).join(", ")}${xs.length > 6 ? ` and ${xs.length - 6} more` : ""}.`);
    }
    const eq = preview.equipment as { active?: boolean; units?: { name: string; ownership: string }[]; restrictions?: { scope: string }[] } | undefined;
    if (eq?.active) {
      const units = eq.units ?? [];
      const what = equipmentName ? `the “${equipmentName}” equipment` : "the chosen equipment";
      lines.push(
        units.length
          ? `Made for ${what}: ${units.map((u) => `${u.name} (${(OWNERSHIP_LABEL[u.ownership] ?? u.ownership).toLowerCase()})`).join(", ")}.`
          : `Made for ${what}.`,
      );
      for (const r of eq.restrictions ?? []) lines.push(`Equipment is limited by the ${r.scope}'s rules.`);
    }
  }
  if (!lines.length) return <p className="text-xs text-mute" data-testid="in-effect">No presets or rules limit this. Your exclusions still apply if you add any.</p>;
  return (
    <ul className="space-y-0.5 text-xs text-text/85" data-testid="in-effect">
      {lines.map((l) => (
        <li key={l}>• {l}</li>
      ))}
    </ul>
  );
}

function CreateForm() {
  const params = useSearchParams();
  const router = useRouter();
  const make = (params.get("make") as Make | null) ?? null;
  const choice = CHOICES.find((c) => c.key === make) ?? null;
  const { operator } = useOperator();
  const [direction, setDirection] = useState("");
  const [quantity, setQuantity] = useState(4);
  const [projectId, setProjectId] = useState(params.get("project") ?? "");
  const [productKinds, setProductKinds] = useState<string[]>(["apparel"]);
  const [pictures, setPictures] = useState(true);
  const [mockups, setMockups] = useState(false);
  const [quality, setQuality] = useState<NonNullable<GenConfig["quality_mode"]>>("balanced");
  const [style, setStyle] = useState("");
  const [palette, setPalette] = useState("");
  const [equipment, setEquipment] = useState<EquipmentSelection | null>(null);
  const [areas, setAreas] = useState<AreaPick[]>([]);
  const [adv, setAdv] = useState<Partial<GenConfig>>({});
  const [presetId, setPresetId] = useState("");
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [result, setResult] = useState<StartedRun | null>(null);
  const projects = useData(() => get<ProjectSummary[]>("/projects", { status: "active" }), []);
  // Presets that carry an action (such as "Develop into a brand") add work of their own, so they
  // stay on "Runs and all controls"; here only plain presets are offered.
  const presets = useData(() => get<Preset[]>("/presets").then((all) => all.filter((p) => !p.action)), []);
  const eqData = useData(() => get<Overview>("/equipment"), []);
  const taxonomy = useData(() => get<TaxonomyView>("/taxonomy"), []);
  const act = useAction();

  // "Generate ideas" from Home starts as written product ideas.
  useEffect(() => {
    if (make === "product" && params.get("pictures") === "0") setPictures(false);
  }, [make]);

  const cfg: GenConfig = useMemo(() => {
    if (!choice) return {};
    const c: GenConfig = {
      ...adv,
      output_types: outputsFor(choice.key, productKinds, pictures, mockups),
      quantity,
      quality_mode: quality,
      direction: [
        direction.trim(),
        choice.key === "product" && !pictures ? `Products: ${productKinds.map((k) => PRODUCT_KINDS.find((p) => p.key === k)?.label.toLowerCase()).join(", ")}.` : "",
      ]
        .filter(Boolean)
        .join("\n"),
      exploration: projectId ? "project" : areas.some((a) => a.state === "include") ? "hybrid" : "unrestricted",
      areas,
      equipment,
    };
    if (projectId) c.project_id = projectId;
    const styles = style.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 8);
    const colours = palette.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 8);
    if (styles.length) c.styles = styles;
    if (colours.length) c.palette = colours;
    return c;
  }, [choice, direction, quantity, projectId, productKinds, pictures, mockups, quality, style, palette, equipment, areas, adv]);
  const key = JSON.stringify([cfg, presetId]);

  useEffect(() => {
    if (!choice) return;
    const t = setTimeout(() => {
      send<Preview>("POST", "/generation/preview", { config: cfg, preset_id: presetId || null, action: null })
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

  const choose = (k: Make) => {
    setResult(null);
    router.push(`/create?make=${k}${projectId ? `&project=${projectId}` : ""}`);
  };
  const eqPresets = eqData.data?.presets ?? [];
  const eqPresetId = equipment?.preset_id ?? "";
  const eqPresetName = eqPresets.find((p) => p.id === eqPresetId)?.name ?? null;
  const setEqPreset = (id: string) => {
    const p = eqPresets.find((x) => x.id === id);
    setEquipment(p ? ({ ...p.selection, preset_id: p.id } as EquipmentSelection) : null);
  };
  const preset = presets.data?.find((p) => p.id === presetId) ?? null;
  const loadPreset = (id: string) => {
    setPresetId(id);
    const p = presets.data?.find((x) => x.id === id);
    if (!p) return;
    const pc = p.config as GenConfig;
    // A preset replaces the form: empty values in it clear what was there before.
    setDirection(pc.direction ?? "");
    setQuantity(pc.quantity ?? 4);
    setEquipment((pc.equipment as EquipmentSelection | null | undefined) ?? null);
    setAreas(pc.areas ?? []);
    setStyle((pc.styles ?? []).join(", "));
    setPalette((pc.palette ?? []).join(", "));
    setQuality(pc.direct_image ? "quick" : (pc.quality_mode ?? "balanced"));
    // Everything else the preset saved (models, effort, visual check, call limits, …) rides
    // along as advanced settings. What to make, and the project, stay this page's choice.
    const { output_types: _o, quantity: _q, direction: _d, exploration: _x, areas: _a, equipment: _e, project_id: _p, styles: _s, palette: _c, brand_options: _b, quality_mode: _qm, direct_image: _di, ...rest } = pc;
    setAdv(rest);
  };
  const project = projects.data?.find((p) => p.id === projectId) ?? null;
  const areaList = (taxonomy.data?.areas ?? []).filter((a) => !EQUIPMENT_KINDS.has(a.kind) && a.slug !== "equipment");
  const picks: Picks = Object.fromEntries(areas.map((a) => [a.area, a.state]));
  const setPicks = (next: Picks) => {
    const old = new Map(areas.map((a) => [a.area, a]));
    setAreas(Object.entries(next).map(([area, state]) => ({ area, state, strength: old.get(area)?.strength ?? "strict", weight: old.get(area)?.weight ?? 1, exception: false }) as AreaPick));
  };
  const blocked = preview?.blocked ?? false;
  const start = () =>
    act.run(async () => {
      const r = await send<StartedRun>("POST", "/generation/runs", { actor: operator, config: cfg, preset_id: presetId || null, action: null });
      setResult(r);
    });

  return (
    <div>
      <PageHeader title="Create" intro="What do you want to make? Pick one, describe it in your own words, and press Generate." />
      <Link href={`/create${projectId ? `?project=${projectId}` : ""}`} className="mb-3 mr-4 inline-block text-sm text-gold hover:underline" data-testid="create-directions">
        ← Use a saved creative direction
      </Link>
      <Link href="/showcase?new=1" className="mb-3 inline-block text-sm text-gold hover:underline" data-testid="create-showcase">
        Already have artwork? Make a Front + Back tee showcase →
      </Link>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" role="radiogroup" aria-label="What do you want to make?">
        {CHOICES.map((c) => (
          <button
            key={c.key}
            type="button"
            role="radio"
            aria-checked={make === c.key}
            onClick={() => choose(c.key)}
            data-testid={`make-${c.key}`}
            className={cx(
              "rounded-lg border p-4 text-left transition",
              make === c.key ? "border-gold bg-gold/10" : "border-line bg-panel hover:border-gold/60",
            )}
          >
            <div className={cx("font-semibold", make === c.key ? "text-gold-hi" : "text-text")}>{c.title}</div>
            <p className="mt-1 text-xs text-mute">{c.body}</p>
          </button>
        ))}
      </div>

      {!choice ? (
        <p className="mt-6 text-sm text-mute">Choose one of the four above to see its options.</p>
      ) : (
        <div className="mt-6 grid gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
          <Card>
            <div className="space-y-4 text-sm" data-testid="create-form">
              <label className="block">
                <span className="text-sm text-text">Describe what you want</span>
                <textarea
                  value={direction}
                  onChange={(e) => setDirection(e.target.value)}
                  maxLength={1500}
                  rows={3}
                  placeholder={choice.placeholder}
                  className={`${input} mt-1 w-full`}
                  aria-label="Describe what you want"
                />
                <span className="text-xs text-mute">Optional. Leave it empty and the factory picks a direction itself.</span>
              </label>

              {choice.key === "product" && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <fieldset>
                    <legend className="text-sm text-text">Which products?</legend>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {PRODUCT_KINDS.map((p) => {
                        const on = productKinds.includes(p.key);
                        return (
                          <button
                            key={p.key}
                            type="button"
                            aria-pressed={on}
                            onClick={() => setProductKinds(on ? productKinds.filter((x) => x !== p.key).length ? productKinds.filter((x) => x !== p.key) : productKinds : [...productKinds, p.key])}
                            className={cx("rounded border px-2 py-1 text-xs", on ? "border-gold bg-gold/10 text-gold" : "border-line text-mute hover:border-gold/50")}
                          >
                            {p.label}
                          </button>
                        );
                      })}
                    </div>
                  </fieldset>
                  <fieldset>
                    <legend className="text-sm text-text">Show me</legend>
                    <div className="mt-1 flex flex-wrap gap-3 text-xs">
                      <label className="flex items-center gap-1">
                        <input type="radio" checked={pictures} onChange={() => setPictures(true)} /> Designs with pictures
                      </label>
                      <label className="flex items-center gap-1">
                        <input type="radio" checked={!pictures} onChange={() => setPictures(false)} /> Written ideas only
                      </label>
                    </div>
                  </fieldset>
                </div>
              )}

              {(choice.key === "artwork" || choice.key === "collection" || (choice.key === "product" && pictures)) && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="block text-sm">
                    Style <span className="text-xs text-mute">(optional)</span>
                    <input value={style} onChange={(e) => setStyle(e.target.value)} placeholder="linocut, bold ink" className={`${input} mt-1 w-full`} />
                  </label>
                  <label className="block text-sm">
                    Colours <span className="text-xs text-mute">(optional)</span>
                    <input value={palette} onChange={(e) => setPalette(e.target.value)} placeholder="black, bone white" className={`${input} mt-1 w-full`} />
                  </label>
                </div>
              )}

              {(choice.key === "artwork" || choice.key === "collection" || (choice.key === "product" && pictures)) && (
                <div className="grid gap-4 sm:grid-cols-2" data-testid="quality-mode">
                  <label className="block text-sm">
                    How much care per piece
                    <select value={quality} onChange={(e) => setQuality(e.target.value as typeof quality)} className={`${input} mt-1 w-full`} aria-label="Quality mode">
                      {QUALITY_MODES.map((m) => (
                        <option key={m.value} value={m.value}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                    <span className="text-xs text-mute">{QUALITY_MODES.find((m) => m.value === quality)?.hint}</span>
                  </label>
                  {choice.key === "product" && (
                    <label className="flex items-start gap-2 pt-6 text-sm">
                      <input type="checkbox" checked={mockups} onChange={(e) => setMockups(e.target.checked)} className="mt-1" />
                      <span>
                        Also make product pictures <span className="text-xs text-mute">(a mockup of the product, separate from the design itself)</span>
                      </span>
                    </label>
                  )}
                </div>
              )}

              {choice.key === "business" && (
                <label className="block text-sm" data-testid="business-equipment">
                  Which equipment should the ideas use?
                  <select value={eqPresetId} onChange={(e) => setEqPreset(e.target.value)} className={`${input} mt-1 w-full`} aria-label="Equipment for the business ideas">
                    <option value="">Any equipment (not limited)</option>
                    {eqPresets.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                  <span className="text-xs text-mute">
                    With equipment chosen, each idea is a sellable line on those machines: who buys it, what to make and which machine makes each item. Machine-by-machine
                    choices are under Advanced.
                  </span>
                </label>
              )}

              <div className="grid gap-4 sm:grid-cols-2">
                <label className="block text-sm">
                  How many {choice.noun}
                  <select value={quantity} onChange={(e) => setQuantity(Number(e.target.value))} className={`${input} mt-1 w-full`} aria-label="How many">
                    {[1, 2, 3, 4, 6, 8, 12].map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block text-sm">
                  Part of a project? <span className="text-xs text-mute">(optional)</span>
                  <select value={projectId} onChange={(e) => setProjectId(e.target.value)} className={`${input} mt-1 w-full`} aria-label="Project">
                    <option value="">No, keep it in the Library</option>
                    {projects.data?.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {(presets.data?.length ?? 0) > 0 && (
                <label className="block text-sm">
                  Start from a saved preset <span className="text-xs text-mute">(optional)</span>
                  <select value={presetId} onChange={(e) => loadPreset(e.target.value)} className={`${input} mt-1 w-full`} aria-label="Saved preset">
                    <option value="">No preset</option>
                    {presets.data?.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </label>
              )}

              <div className="rounded-md border border-line">
                <button type="button" className="w-full px-3 py-2 text-left text-sm text-gold hover:underline" onClick={() => setAdvancedOpen(!advancedOpen)} aria-expanded={advancedOpen}>
                  {advancedOpen ? "▾" : "▸"} Advanced: equipment, areas to include or avoid, references and model settings
                </button>
                {advancedOpen && (
                  <div className="space-y-4 border-t border-line p-3" data-testid="create-advanced">
                    <section>
                      <h3 className="mb-1 text-xs font-semibold uppercase tracking-[0.14em] text-gold">Equipment</h3>
                      <EquipmentSelectionEditor value={equipment} onChange={setEquipment} compact />
                    </section>
                    <section>
                      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
                        <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-gold">Creative areas to include or avoid</h3>
                        <PickSummary picks={picks} areas={areaList} />
                      </div>
                      <AreaPicker areas={areaList} picks={picks} onChange={setPicks} inherited={inherited} height="max-h-56" />
                      <p className="mt-1 text-[11px] text-mute">
                        Your global exclusions always apply.{" "}
                        <Link href="/exclusions" className="text-gold hover:underline">
                          Manage exclusions
                        </Link>
                      </p>
                    </section>
                    <section>
                      <h3 className="mb-1 text-xs font-semibold uppercase tracking-[0.14em] text-gold">References</h3>
                      <p className="text-xs text-mute">
                        {project ? (
                          <>
                            The project&apos;s items are the references. Set each one&apos;s role and strength in{" "}
                            <Link href={`/projects?id=${project.id}&tab=references`} className="text-gold hover:underline">
                              {project.name}, References
                            </Link>
                            .
                          </>
                        ) : (
                          <>Choose a project above to use its artwork and ideas as references. To start from one artwork, open it in the Library and choose Edit artwork.</>
                        )}
                      </p>
                    </section>
                    <section className="grid gap-3 md:grid-cols-2">
                      <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-gold md:col-span-2">Model settings</h3>
                      <Slider label="Creative freedom" value={adv.creative_freedom ?? 3} onChange={(v) => setAdv({ ...adv, creative_freedom: v })} low="follow closely" high="free" />
                      <Slider label="Originality" value={adv.originality ?? 3} onChange={(v) => setAdv({ ...adv, originality: v })} low="familiar" high="surprising" />
                      <label className="text-xs text-mute">
                        Reasoning model (Claude Code)
                        <input value={adv.reasoning_model ?? ""} onChange={(e) => setAdv({ ...adv, reasoning_model: e.target.value.trim() || null })} placeholder="default" className={`${input} mt-0.5 w-full`} />
                      </label>
                      <label className="text-xs text-mute">
                        Reasoning effort
                        <select value={adv.reasoning_effort ?? ""} onChange={(e) => setAdv({ ...adv, reasoning_effort: (e.target.value || null) as GenConfig["reasoning_effort"] })} className={`${input} mt-0.5 w-full`}>
                          <option value="">default</option>
                          {["low", "medium", "high", "xhigh", "max"].map((x) => (
                            <option key={x}>{x}</option>
                          ))}
                        </select>
                      </label>
                      <label className="text-xs text-mute">
                        Check pictures against exclusions
                        <select value={adv.visual_check ?? "auto"} onChange={(e) => setAdv({ ...adv, visual_check: e.target.value as GenConfig["visual_check"] })} className={`${input} mt-0.5 w-full`}>
                          <option value="auto">when there are strict exclusions</option>
                          <option value="on">always</option>
                          <option value="off">off (text checks only)</option>
                        </select>
                      </label>
                      <label className="text-xs text-mute">
                        Most AI calls this run may make
                        <input type="number" min={1} max={200} value={adv.max_external_calls ?? 40} onChange={(e) => setAdv({ ...adv, max_external_calls: Math.max(1, Math.min(200, Number(e.target.value) || 40)) })} className={`${input} mt-0.5 w-full`} />
                      </label>
                    </section>
                    <p className="text-[11px] text-mute">
                      Every other setting (output mixes, distribution, aspect, retries, brand development) is in{" "}
                      <Link href="/generate" className="text-gold hover:underline">
                        Runs and all controls
                      </Link>
                      .
                    </p>
                  </div>
                )}
              </div>
            </div>
          </Card>

          <div className="space-y-3">
            <Card title="Ready to generate">
              <div className="space-y-3">
                <ErrorBox error={previewError} />
                {preview?.conflicts.map((c, i) => (
                  <p key={i} className={cx("rounded border px-2 py-1 text-xs", preview.blocked ? "border-bad/60 text-bad" : "border-warn/60 text-warn")}>
                    {String(c.message ?? c.kind)}
                  </p>
                ))}
                <InEffect preview={preview} project={project?.name ?? null} preset={preset?.name ?? null} equipmentName={eqPresetName} />
                <ErrorBox error={act.error} />
                <Button tone="gold" disabled={!operator || act.busy || blocked || !preview} onClick={() => void start()}>
                  {blocked ? "Can't generate with these settings" : `Generate ${quantity} ${choice.noun}`}
                </Button>
                {!operator && <p className="text-xs text-warn">Choose who you are at the bottom of the menu first.</p>}
                <p className="text-[11px] text-mute">
                  {preview ? `Up to ${preview.estimated_calls} AI calls on your Claude${cfg.output_types?.some((t) => t !== "product_concepts" && t !== "business_opportunities") ? " and ChatGPT" : ""} plan. ` : ""}
                  Never a paid API.
                </p>
                {result && (
                  <div className={cx("rounded-md border px-3 py-2 text-sm", result.job ? "border-ok/50 text-ok" : "border-gold/50 text-gold")} data-testid="create-result">
                    {result.job ? "Started. New results appear in the Library as they are made." : result.message}{" "}
                    <Link href={`/generate?run=${result.run.id}`} className="underline">
                      Follow its progress
                    </Link>
                  </div>
                )}
              </div>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}

/** Create starts from a saved creative direction; the four plain choices stay one click away. */
function CreateStart() {
  const params = useSearchParams();
  const router = useRouter();
  const scratch = params.get("make") !== null || params.get("scratch") === "1";
  if (scratch) return <CreateForm />;
  const url: StudioUrl = { direction: params.get("direction"), project: params.get("project"), run: params.get("run") };
  const go = (u: StudioUrl) => {
    const q = new URLSearchParams();
    if (u.direction) q.set("direction", u.direction);
    if (u.project) q.set("project", u.project);
    if (u.run) q.set("run", u.run);
    router.replace(`/create${q.size ? `?${q}` : ""}`);
  };
  return (
    <div>
      <PageHeader title="Create" intro="Pick a saved creative direction, choose how to start, check the short summary and press Generate." />
      <Link href="/showcase?new=1" className="mb-3 inline-block text-sm text-gold hover:underline" data-testid="create-showcase">
        Already have artwork? Make a Front + Back tee showcase →
      </Link>
      <DirectionStudio url={url} onUrl={go} onScratch={() => router.push(`/create?scratch=1${url.project ? `&project=${url.project}` : ""}`)} />
    </div>
  );
}

export default function CreatePage() {
  return (
    <Suspense fallback={<Loading />}>
      <CreateStart />
    </Suspense>
  );
}
