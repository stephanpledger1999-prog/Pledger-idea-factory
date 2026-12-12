"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { assetUrl, get, send, type ArtworkPage, type Job, type TaxonomyView } from "@/lib/api";
import type { Overview } from "@/lib/equipment";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { AreaPicker, PickSummary, type Picks } from "@/components/AreaPicker";
import { Button, Card, ErrorBox, cx, input, when } from "@/components/ui";
import { ArtControls } from "@/components/ArtControls";
import { StyleStudio } from "@/components/StyleStudio";
import { asBlend } from "@/lib/visualStyles";
import { lookLine } from "@/lib/artDirection";
import {
  ASPECTS,
  GARMENTS,
  LETTERING,
  PLACEMENTS,
  QUANTITIES,
  SCOPES,
  TYPE_LAYOUTS,
  VARIETY,
  blankDirection,
  toInput,
  type Aspect,
  type Controls,
  type Direction,
  type DirectionIn,
  type Preferences,
  type ReferenceTrait,
  type Starter,
} from "@/lib/directions";

const EQUIPMENT_KINDS = new Set(["equipment_category", "equipment_type"]);
const list = (s: string) =>
  s
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);

/** A direction keeps at most this many references, artwork and uploads together (the API's limit). */
export const REF_LIMIT = 12;

/** Recent artwork to tick as references (a direction's own, or a batch's). */
export function ReferencePicker({
  value,
  onChange,
  projectId,
  onInfo,
  max = REF_LIMIT,
}: {
  value: string[];
  onChange: (ids: string[]) => void;
  projectId?: string | null;
  onInfo?: (id: string, title: string, image: string | null) => void;
  /** How many may be ticked (fewer when uploads already use some of a direction's 12). */
  max?: number;
}) {
  const [q, setQ] = useState("");
  const page = useData(() => get<ArtworkPage>("/artwork", { q, limit: 24, collection: projectId || undefined }), [q, projectId]);
  const toggle = (id: string) => {
    if (value.includes(id)) return onChange(value.filter((x) => x !== id));
    if (value.length >= max) return;
    const a = page.data?.items.find((x) => x.id === id);
    if (a && onInfo) onInfo(id, a.title, a.thumbnail_asset_id ?? a.master_asset_id ?? null);
    onChange([...value, id]);
  };
  return (
    <div className="space-y-2" data-testid="reference-picker">
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={projectId ? "Search this project's artwork" : "Search your artwork"} className={`${input} w-full`} aria-label="Search references" />
      <div className="grid max-h-64 grid-cols-4 gap-1.5 overflow-y-auto sm:grid-cols-6">
        {page.data?.items.map((a) => {
          const on = value.includes(a.id);
          return (
            <button
              key={a.id}
              type="button"
              aria-pressed={on}
              title={a.title}
              onClick={() => toggle(a.id)}
              className={cx("relative overflow-hidden rounded border", on ? "border-gold ring-1 ring-gold" : "border-line hover:border-gold/50")}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={assetUrl(a.thumbnail_asset_id ?? a.master_asset_id)} alt={a.title} className="art-surface aspect-square w-full object-contain" />
              {on && <span className="absolute right-0.5 top-0.5 rounded bg-gold px-1 text-[10px] font-bold text-ink">✓</span>}
            </button>
          );
        })}
      </div>
      <p className="text-[11px] text-mute">
        {value.length ? `${value.length} chosen. ` : ""}
        {value.length >= max ? `That is the most (${REF_LIMIT} references in all); untick one to choose another. ` : ""}Used for mood and quality, never copied.
      </p>
    </div>
  );
}

type RefInfo = Record<string, { title: string; image: string | null }>;

/** Each reference with what the person likes about it, uploads included (ADR 0033). The
 * chosen traits are turned into reusable guidance by "Learn from these references". */
function ReferenceTraits({ traits, info, onChange }: { traits: ReferenceTrait[]; info: RefInfo; onChange: (t: ReferenceTrait[]) => void }) {
  if (!traits.length) return null;
  const set = (i: number, t: Partial<ReferenceTrait>) => onChange(traits.map((x, j) => (j === i ? { ...x, ...t } : x)));
  return (
    <ul className="space-y-2" data-testid="reference-traits">
      {traits.map((t, i) => {
        const shown = info[t.id];
        const aspects = (t.aspects ?? []) as Aspect[];
        return (
          <li key={t.id} className="flex gap-2 rounded border border-line p-2" data-testid="reference-trait">
            {shown?.image ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={assetUrl(shown.image)} alt={shown.title} className="art-surface h-16 w-16 shrink-0 rounded object-contain" />
            ) : (
              <div className="h-16 w-16 shrink-0 rounded bg-ink" />
            )}
            <div className="min-w-0 flex-1 space-y-1">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="truncate">
                  {shown?.title ?? "Reference"} <span className="text-mute">{t.kind === "upload" ? "(your upload)" : "(your artwork)"}</span>
                </span>
                {t.kind === "upload" && (
                  <button type="button" className="text-mute hover:text-bad" onClick={() => onChange(traits.filter((_, j) => j !== i))} aria-label={`Remove ${shown?.title ?? "upload"}`}>
                    ✕
                  </button>
                )}
              </div>
              <div className="flex flex-wrap gap-1" role="group" aria-label={`What you like about ${shown?.title ?? "this reference"}`}>
                {ASPECTS.map((a) => {
                  const on = aspects.includes(a.key);
                  return (
                    <button
                      key={a.key}
                      type="button"
                      aria-pressed={on}
                      onClick={() => set(i, { aspects: on ? aspects.filter((x) => x !== a.key) : [...aspects, a.key] })}
                      className={cx("rounded-full border px-1.5 py-0.5 text-[11px]", on ? "border-gold bg-gold/10 text-gold" : "border-line text-mute hover:border-gold/60")}
                    >
                      {a.label}
                    </button>
                  );
                })}
              </div>
              {t.guidance ? (
                <textarea
                  value={t.guidance}
                  onChange={(e) => set(i, { guidance: e.target.value })}
                  maxLength={900}
                  rows={2}
                  className={`${input} w-full text-[11px]`}
                  aria-label={`What was learned from ${shown?.title ?? "this reference"}`}
                />
              ) : (
                aspects.length > 0 && <p className="text-[11px] text-mute">Not learned yet: use “Learn from these references”.</p>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

const isAnimeGym = (name: string) => /anime\s*gym/i.test(name);

/** Create or change a saved creative direction. */
export function DirectionEditor({ existing, start, onSaved, onCancel }: { existing: Direction | null; start?: Partial<DirectionIn>; onSaved: (d: Direction) => void; onCancel: () => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [d, setD] = useState<DirectionIn>(() => ({ ...blankDirection(), ...(existing ? toInput(existing) : {}), ...(start ?? {}) }));
  const [saved, setSaved] = useState<Direction | null>(existing);
  const [styles, setStyles] = useState(d.art_styles?.join(", ") ?? "");
  const [palette, setPalette] = useState(d.palette?.join(", ") ?? "");
  const [avoid, setAvoid] = useState(d.avoid?.join(", ") ?? "");
  const [looks, setLooks] = useState(d.avoid_look?.join(", ") ?? "");
  const [showAreas, setShowAreas] = useState(false);
  const [info, setInfo] = useState<RefInfo>(() => Object.fromEntries((existing?.reference_traits ?? []).map((t) => [t.id, { title: t.title, image: t.image ?? null }])));
  const [study, setStudy] = useState<Job | null>(null);
  // A reference study is running: saving waits for it, so its result is not overwritten.
  const learning = study?.state === "running";
  const [refNote, setRefNote] = useState("");
  const eq = useData(() => get<Overview>("/equipment"), []);
  const taxonomy = useData(() => get<TaxonomyView>("/taxonomy"), []);
  const areas = (taxonomy.data?.areas ?? []).filter((a) => !EQUIPMENT_KINDS.has(a.kind) && a.slug !== "equipment");
  const picks: Picks = Object.fromEntries([...(d.include_areas ?? []).map((a) => [a, "include"]), ...(d.avoid_areas ?? []).map((a) => [a, "exclude"])]);
  const setPicks = (p: Picks) =>
    setD({
      ...d,
      include_areas: Object.entries(p)
        .filter(([, v]) => v === "include")
        .map(([k]) => k),
      avoid_areas: Object.entries(p)
        .filter(([, v]) => v === "exclude")
        .map(([k]) => k),
    });
  const garments = d.garments ?? [];
  const traits = (d.reference_traits ?? []) as ReferenceTrait[];
  const refIds = (d.reference_artwork_ids ?? []) as string[];
  // Artwork references and their traits move together; uploads are references by themselves.
  const uploads = traits.filter((t) => t.kind === "upload").length;
  const setRefs = (all: string[]) => {
    const ids = all.slice(0, Math.max(0, REF_LIMIT - uploads));
    const kept = traits.filter((t) => t.kind === "upload" || ids.includes(t.id));
    const added = ids.filter((id) => !kept.some((t) => t.id === id)).map((id) => ({ kind: "artwork" as const, id, aspects: [], guidance: "" }));
    setD({ ...d, reference_artwork_ids: ids, reference_traits: [...kept, ...added] });
  };
  const body = () => ({ ...d, actor: operator, art_styles: list(styles), palette: list(palette), avoid: list(avoid), avoid_look: list(looks) });
  const persist = async () => {
    if (learning) throw new Error("Still learning from your references; save again when it finishes.");
    const r = saved ? await send<Direction>("PUT", `/creative-directions/${saved.id}`, body()) : await send<Direction>("POST", "/creative-directions", body());
    setSaved(r);
    return r;
  };
  const save = () => act.run(async () => onSaved(await persist()));
  const archive = () =>
    act.run(async () => {
      if (!saved) return;
      onSaved(await send<Direction>("POST", `/creative-directions/${saved.id}/archive`, { actor: operator, archived: true }));
    });
  const upload = (files: FileList | null) =>
    act.run(async () => {
      const chosen = Array.from(files ?? []);
      const room = Math.max(0, REF_LIMIT - traits.length);
      setRefNote(chosen.length > room ? `A direction keeps ${REF_LIMIT} references at most, so ${room ? `only the first ${room}` : "none"} of these ${chosen.length === 1 ? "was" : "were"} added.` : "");
      for (const f of chosen.slice(0, room)) {
        const data = await new Promise<string>((resolve, reject) => {
          const r = new FileReader();
          r.onload = () => resolve(String(r.result));
          r.onerror = () => reject(new Error(`could not read ${f.name}`));
          r.readAsDataURL(f);
        });
        const up = await send<{ id: string; title: string; image: string }>("POST", "/creative-directions/reference-uploads", { actor: operator, filename: f.name, data_base64: data });
        setInfo((i) => ({ ...i, [up.id]: { title: up.title, image: up.image } }));
        setD((cur) => ({ ...cur, reference_traits: [...((cur.reference_traits ?? []) as ReferenceTrait[]), { kind: "upload", id: up.id, aspects: [], guidance: "" }] }));
      }
    });
  // Save, then let the art critic look at the references and write the guidance.
  const learn = () =>
    act.run(async () => {
      const r = await persist();
      setStudy(await send<Job>("POST", `/creative-directions/${r.id}/references/study`, { actor: operator }));
    });
  useEffect(() => {
    if (!learning || !study) return;
    const t = setInterval(() => {
      void get<Job[]>("/jobs").then(async (all) => {
        const mine = all.find((j) => j.id === study.id);
        if (!mine || mine.state === "running") return;
        // Take in what the study wrote before saving is allowed again, so a save never
        // sends the references as they were before the study.
        if (saved) {
          const fresh = await get<Direction>(`/creative-directions/${saved.id}`);
          setSaved(fresh);
          setD((cur) => ({ ...cur, reference_traits: toInput(fresh).reference_traits, reference_guidance: fresh.reference_guidance }));
        }
        setStudy(mine);
      });
    }, 3000);
    return () => clearInterval(t);
  }, [learning, study?.id]);
  const applyStarter = () =>
    act.run(async () => {
      if (!saved) return;
      // Save what was typed first, so the starter only changes the look and keeps every other edit.
      const base = await persist();
      const r = await send<Direction>("POST", `/creative-directions/${base.id}/apply-starter`, { actor: operator, starter: "anime_gym_streetwear" });
      setSaved(r);
      const next = toInput(r);
      setD(next);
      setStyles(next.art_styles?.join(", ") ?? "");
      setPalette(next.palette?.join(", ") ?? "");
      setLooks(next.avoid_look?.join(", ") ?? "");
    });
  const picked = traits.filter((t) => (t.aspects ?? []).length > 0).length;
  return (
    <Card title={saved ? `Edit “${saved.name}”` : "New creative direction"}>
      <div className="space-y-3 text-sm" data-testid="direction-editor">
        <label className="block">
          Name
          <input value={d.name} onChange={(e) => setD({ ...d, name: e.target.value })} maxLength={80} className={`${input} mt-1 w-full`} aria-label="Direction name" placeholder="For example: Anime Gym Streetwear" />
        </label>
        {saved && isAnimeGym(saved.name) && (
          <div className="flex flex-wrap items-center gap-2 rounded border border-gold/50 bg-gold/5 p-2 text-xs" data-testid="apply-starter">
            <span className="flex-1">Update this direction to the latest Anime Gym Streetwear look: mature seinen and dark fantasy ink, symbolic, no chibi or cartoon gym gear. Your name, garments, references and exclusions stay.</span>
            <Button small tone="gold" disabled={!operator || act.busy || learning} onClick={() => void applyStarter()}>
              Apply the mature look
            </Button>
          </div>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            Artwork styles <span className="text-xs text-mute">(comma separated)</span>
            <input value={styles} onChange={(e) => setStyles(e.target.value)} className={`${input} mt-1 w-full`} aria-label="Artwork styles" placeholder="mature dark fantasy ink, engraved linework" />
          </label>
          <label className="block">
            Slogan tone
            <input value={d.slogan_tone ?? ""} onChange={(e) => setD({ ...d, slogan_tone: e.target.value })} maxLength={300} className={`${input} mt-1 w-full`} aria-label="Slogan tone" placeholder="serious lifting language with dry humour" />
          </label>
        </div>
        <div className="rounded border border-line p-2" data-testid="look-and-feel">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-[0.14em] text-gold">Look and feel</h3>
          <ArtControls
            value={(d.controls ?? {}) as Partial<Controls>}
            onChange={(c) => setD({ ...d, controls: c })}
            methods={(d.interpretations ?? []) as string[]}
            onMethods={(m) => setD({ ...d, interpretations: m as DirectionIn["interpretations"] })}
          />
          <div className="mt-3">
            <StyleStudio
              testId="direction-styles"
              title="Visual styles"
              value={asBlend(d.style_blend ?? {})}
              onChange={(b) => setD({ ...d, style_blend: b })}
              context={{ directionId: existing?.id ?? null, text: [d.subject_matter, d.meaning, d.audience].filter(Boolean).join(". "), controls: (d.controls ?? null) as Record<string, unknown> | null, garments: (d.garments ?? []) as string[], placement: d.placement ?? "" }}
            />
          </div>
          <label className="mt-3 block text-sm">
            Looks to avoid <span className="text-xs text-mute">(comma separated; art direction, not content rules)</span>
            <input value={looks} onChange={(e) => setLooks(e.target.value)} className={`${input} mt-1 w-full`} aria-label="Looks to avoid" placeholder="chibi characters, cute mascots, cartoon gym equipment" />
          </label>
        </div>
        <div className="rounded border border-line p-2" data-testid="separate-inputs">
          <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-gold">Who it's for, what it shows, what it means</h3>
          <p className="mb-2 text-[11px] text-mute">Kept apart on purpose: a shirt for lifters can show a fallen knight or a dragon; the link to lifting can come from the meaning and the slogan.</p>
          <div className="grid gap-2 sm:grid-cols-3">
            <label className="block text-xs">
              For (audience)
              <textarea value={d.audience ?? ""} onChange={(e) => setD({ ...d, audience: e.target.value })} maxLength={300} rows={2} className={`${input} mt-1 w-full`} aria-label="Audience" placeholder="people who train seriously and love manga" />
            </label>
            <label className="block text-xs">
              Shows (subject matter)
              <textarea value={d.subject_matter ?? ""} onChange={(e) => setD({ ...d, subject_matter: e.target.value })} maxLength={300} rows={2} className={`${input} mt-1 w-full`} aria-label="Subject matter" placeholder="fallen knights, dragons, ruined cathedrals" />
            </label>
            <label className="block text-xs">
              Means (emotional meaning)
              <textarea value={d.meaning ?? ""} onChange={(e) => setD({ ...d, meaning: e.target.value })} maxLength={300} rows={2} className={`${input} mt-1 w-full`} aria-label="Meaning" placeholder="perseverance, carrying weight, rising after defeat" />
            </label>
          </div>
        </div>
        <fieldset>
          <legend>Garments</legend>
          <div className="mt-1 flex flex-wrap gap-1">
            {GARMENTS.map((g) => {
              const on = garments.includes(g.key);
              return (
                <button
                  key={g.key}
                  type="button"
                  aria-pressed={on}
                  onClick={() => setD({ ...d, garments: on ? garments.filter((x) => x !== g.key) : [...garments, g.key] })}
                  className={cx("rounded border px-2 py-1 text-xs", on ? "border-gold bg-gold/10 text-gold" : "border-line text-mute hover:border-gold/50")}
                >
                  {g.label}
                </button>
              );
            })}
          </div>
        </fieldset>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            Placement
            <select value={d.placement} onChange={(e) => setD({ ...d, placement: e.target.value as DirectionIn["placement"] })} className={`${input} mt-1 w-full`} aria-label="Placement">
              {PLACEMENTS.map((p) => (
                <option key={p.key} value={p.key}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            Words
            <select value={d.lettering} onChange={(e) => setD({ ...d, lettering: e.target.value as DirectionIn["lettering"] })} className={`${input} mt-1 w-full`} aria-label="Words">
              {LETTERING.map((p) => (
                <option key={p.key} value={p.key}>
                  {p.label}
                </option>
              ))}
            </select>
            <span className="text-xs text-mute">{LETTERING.find((x) => x.key === d.lettering)?.hint}</span>
          </label>
        </div>
        {d.lettering === "separate" && d.placement !== "artwork_only" && (
          <label className="block">
            Slogan layout
            <select value={d.type_layout ?? "above"} onChange={(e) => setD({ ...d, type_layout: e.target.value as DirectionIn["type_layout"] })} className={`${input} mt-1 w-full`} aria-label="Slogan layout">
              {TYPE_LAYOUTS.map((t) => (
                <option key={t.key} value={t.key}>
                  {t.label}
                </option>
              ))}
            </select>
            <span className="text-xs text-mute">{TYPE_LAYOUTS.find((t) => t.key === (d.type_layout ?? "above"))?.hint}</span>
          </label>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            Equipment
            {/* Wait for the presets, so a saved choice never shows as "Any equipment". */}
            {eq.data ? (
              <select value={d.equipment_preset_id ?? ""} onChange={(e) => setD({ ...d, equipment_preset_id: e.target.value || null })} className={`${input} mt-1 w-full`} aria-label="Equipment preset">
                <option value="">Any equipment (not limited)</option>
                {eq.data.presets.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            ) : (
              <p className="mt-1 text-xs text-mute">Loading equipment presets…</p>
            )}
          </label>
          <label className="block">
            Colours <span className="text-xs text-mute">(optional)</span>
            <input value={palette} onChange={(e) => setPalette(e.target.value)} className={`${input} mt-1 w-full`} aria-label="Colours" placeholder="bone white, ink black, aged gold" />
          </label>
        </div>
        <label className="block">
          Avoid <span className="text-xs text-mute">(content: characters, logos, subjects; comma separated)</span>
          <input value={avoid} onChange={(e) => setAvoid(e.target.value)} className={`${input} mt-1 w-full`} aria-label="Avoid" placeholder="existing anime characters, copyrighted logos" />
        </label>
        <label className="block">
          Notes for every batch <span className="text-xs text-mute">(optional)</span>
          <textarea value={d.notes ?? ""} onChange={(e) => setD({ ...d, notes: e.target.value })} maxLength={600} rows={2} className={`${input} mt-1 w-full`} aria-label="Notes" />
        </label>
        <details className="rounded border border-line p-2" open={traits.length > 0}>
          <summary className="cursor-pointer text-gold">
            References ({traits.length}){picked ? ` · liked traits on ${picked}` : ""}
          </summary>
          {/* Locked while the references are being studied, so nothing typed meanwhile is lost when the result arrives. */}
          <fieldset disabled={learning} className="m-0 mt-2 min-w-0 space-y-2 border-0 p-0" data-testid="references-editor">
            <p className="text-[11px] text-mute">Pick your artwork or upload images, then mark what you like about each one. The factory turns those traits into guidance for new, original work; images are never copied or sent to the image model.</p>
            {learning && <p className="text-[11px] text-gold">Learning from your references… editing them is paused until it finishes.</p>}
            <ReferencePicker value={refIds} max={REF_LIMIT - uploads} onChange={setRefs} onInfo={(id, title, image) => setInfo((i) => ({ ...i, [id]: { title, image } }))} />
            <label className="inline-flex cursor-pointer items-center gap-2 rounded border border-line px-2 py-1 text-xs hover:border-gold">
              Upload reference images
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                multiple
                className="hidden"
                onChange={(e) => {
                  void upload(e.target.files);
                  e.target.value = "";
                }}
                disabled={!operator || act.busy || traits.length >= REF_LIMIT}
                data-testid="reference-upload"
              />
            </label>
            {refNote && <p className="text-[11px] text-warn" data-testid="reference-limit">{refNote}</p>}
            <ReferenceTraits traits={traits} info={info} onChange={(t) => setD({ ...d, reference_traits: t })} />
            {traits.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <Button small tone="gold" disabled={!operator || act.busy || learning || picked === 0 || (d.name ?? "").trim().length < 2} onClick={() => void learn()}>
                  {learning ? "Learning…" : "Learn from these references"}
                </Button>
                <span className="text-mute">{picked === 0 ? "Mark what you like on at least one first." : "Saves the direction, then one image-reading call on your plan."}</span>
              </div>
            )}
            {study && study.state !== "running" && study.state !== "finished" && <p className="text-xs text-warn">Reference study {study.state}. {study.log_tail.slice(-1)[0] ?? ""}</p>}
            {(d.reference_guidance || study?.state === "finished") && (
              <label className="block text-xs">
                What your references taught <span className="text-mute">(used in every batch; edit freely)</span>
                <textarea value={d.reference_guidance ?? ""} onChange={(e) => setD({ ...d, reference_guidance: e.target.value })} maxLength={1500} rows={3} className={`${input} mt-1 w-full`} aria-label="Reference guidance" />
              </label>
            )}
            <input value={d.reference_notes ?? ""} onChange={(e) => setD({ ...d, reference_notes: e.target.value })} maxLength={600} className={`${input} w-full`} placeholder="Anything else to take from them (optional)" aria-label="Reference notes" />
          </fieldset>
        </details>
        <div className="rounded border border-line p-2">
          <button type="button" className="text-gold hover:underline" onClick={() => setShowAreas(!showAreas)} aria-expanded={showAreas}>
            {showAreas ? "▾" : "▸"} Creative areas to focus on or exclude
          </button>{" "}
          <PickSummary picks={picks} areas={areas} />
          {showAreas && <AreaPicker areas={areas} picks={picks} onChange={setPicks} height="max-h-56" />}
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            Default variety
            <select value={d.variety} onChange={(e) => setD({ ...d, variety: e.target.value as DirectionIn["variety"] })} className={`${input} mt-1 w-full`}>
              {VARIETY.map((v) => (
                <option key={v.key} value={v.key}>
                  {v.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            Default batch size
            <select value={d.quantity} onChange={(e) => setD({ ...d, quantity: Number(e.target.value) })} className={`${input} mt-1 w-full`}>
              {QUANTITIES.map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
        </div>
        <ErrorBox error={act.error} />
        <div className="flex flex-wrap gap-2">
          <Button tone="gold" disabled={!operator || act.busy || learning || (d.name ?? "").trim().length < 2} onClick={() => void save()}>
            {saved ? "Save changes" : "Save direction"}
          </Button>
          <Button onClick={onCancel}>Cancel</Button>
          {saved && (
            <Button tone="ghost" onClick={() => void archive()}>
              Archive
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}

/** Saved directions as one-click cards, plus ready-made starters not saved yet. */
export function DirectionPicker({
  directions,
  starters,
  selected,
  onPick,
  onNew,
  onEdit,
  onStarter,
}: {
  directions: Direction[];
  starters: Starter[];
  selected: string | null;
  onPick: (d: Direction) => void;
  onNew: () => void;
  onEdit: (d: Direction) => void;
  onStarter: (s: Starter) => void;
}) {
  const names = new Set(directions.map((d) => d.name.toLowerCase()));
  const fresh = starters.filter((s) => !names.has(s.name.toLowerCase()));
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" role="radiogroup" aria-label="Creative direction" data-testid="direction-picker">
      {directions.map((d) => (
        <div key={d.id} className={cx("rounded-lg border p-3", selected === d.id ? "border-gold bg-gold/10" : "border-line bg-panel")}>
          <button type="button" role="radio" aria-checked={selected === d.id} onClick={() => onPick(d)} className="block w-full text-left" data-testid="direction-card">
            <div className={cx("font-semibold", selected === d.id ? "text-gold-hi" : "text-text")}>{d.name}</div>
            <p className="mt-1 line-clamp-3 text-xs text-mute">
              {[d.art_styles.join(", "), d.garments.map((g) => GARMENTS.find((x) => x.key === g)?.label ?? g).join(", "), d.slogan_tone].filter(Boolean).join(" · ")}
            </p>
            {lookLine(d.controls) && <p className="mt-1 text-[11px] text-gold/80">Look: {lookLine(d.controls)}</p>}
            {d.equipment_name && <p className="mt-1 text-[11px] text-mute">Equipment: {d.equipment_name}</p>}
          </button>
          <button type="button" onClick={() => onEdit(d)} className="mt-1 text-xs text-gold hover:underline">
            Edit
          </button>
        </div>
      ))}
      {fresh.map((s) => (
        <button key={s.key} type="button" onClick={() => onStarter(s)} className="rounded-lg border border-dashed border-gold/50 p-3 text-left hover:border-gold" data-testid={`starter-${s.key}`}>
          <div className="font-semibold text-gold">+ {s.name}</div>
          <p className="mt-1 text-xs text-mute">{s.description}</p>
          <p className="mt-1 text-[11px] text-mute">Ready-made: review it and save.</p>
        </button>
      ))}
      <button type="button" onClick={onNew} className="rounded-lg border border-dashed border-line p-3 text-left text-sm text-mute hover:border-gold/60 hover:text-gold" data-testid="new-direction">
        + New creative direction
      </button>
    </div>
  );
}

/** Review or reset what the factory learned from quick feedback (a person's or a project's). */
export function LearnedPreferences({ projectId, compact }: { projectId?: string | null; compact?: boolean }) {
  const { operator } = useOperator();
  const prefs = useData(() => (operator ? get<Preferences>("/creative/preferences", { actor: operator, project_id: projectId ?? undefined }) : Promise.resolve(null)), [operator, projectId]);
  const act = useAction();
  const [open, setOpen] = useState(!compact);
  const reset = (body: Record<string, unknown>) =>
    act.run(async () => {
      await send("POST", "/creative/preferences/reset", { actor: operator, ...body });
      await prefs.reload();
    });
  const items = prefs.data?.items ?? [];
  if (!operator) return null;
  return (
    <div className="space-y-2 text-xs" data-testid="learned-preferences">
      <button type="button" className="text-gold hover:underline" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? "▾" : "▸"} {projectId ? "What this project learned from your feedback" : "Learned preferences"} ({items.length})
      </button>
      {open && (
        <>
          <p className="text-mute">{prefs.data?.note}</p>
          <ErrorBox error={act.error} />
          {items.length === 0 ? (
            <p className="text-mute">Nothing learned yet. Use Favorite, More like this, Too literal and the other buttons beside results.</p>
          ) : (
            <ul className="max-h-64 divide-y divide-line/50 overflow-y-auto">
              {items.map((p) => (
                <li key={p.id} className="flex items-center gap-2 py-1">
                  <span className={cx("w-24 shrink-0", p.verdict === "like" ? "text-ok" : "text-warn")}>{p.tag_label ?? `${p.verdict} ${p.aspect_label.toLowerCase()}`}</span>
                  <Link href={`/artwork?id=${p.artwork_id}`} className="truncate hover:text-gold">
                    {p.artwork_title}
                  </Link>
                  <span className="truncate text-mute">{p.value}</span>
                  <span className="ml-auto shrink-0 text-mute">
                    {SCOPES.find((s) => s.key === p.scope)?.label}
                    {p.project_name ? ` · ${p.project_name}` : ""}
                    {p.direction_name ? ` · ${p.direction_name}` : ""} · {when(p.created_at)}
                  </span>
                  <button type="button" className="shrink-0 text-mute hover:text-bad" onClick={() => void reset({ ids: [p.id] })} aria-label={`Forget ${p.tag_label ?? p.aspect_label} on ${p.artwork_title}`}>
                    ✕
                  </button>
                </li>
              ))}
            </ul>
          )}
          {items.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {projectId ? (
                <Button small onClick={() => void reset({ scope: "all", project_id: projectId })} disabled={act.busy}>
                  Reset this project&apos;s learning
                </Button>
              ) : (
                <>
                  <Button small onClick={() => void reset({ scope: "future" })} disabled={act.busy}>
                    Reset “Everything” learning
                  </Button>
                  <Button small tone="danger" onClick={() => void reset({ scope: "all" })} disabled={act.busy}>
                    Reset everything
                  </Button>
                </>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

/** Keep a value in step with a prop that changes (e.g. a direction's default). */
export function useSynced<T>(value: T, deps: unknown[]): [T, (v: T) => void] {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), deps);
  return [v, setV];
}

export function useDirections() {
  const directions = useData(() => get<Direction[]>("/creative-directions"), []);
  const starters = useData(() => get<Starter[]>("/creative-directions-starters"), []);
  const byId = useMemo(() => new Map((directions.data ?? []).map((d) => [d.id, d])), [directions.data]);
  return { directions, starters, byId };
}
