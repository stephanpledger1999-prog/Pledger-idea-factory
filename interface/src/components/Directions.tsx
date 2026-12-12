"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { assetUrl, get, send, type ArtworkPage, type TaxonomyView } from "@/lib/api";
import type { Overview } from "@/lib/equipment";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { AreaPicker, PickSummary, type Picks } from "@/components/AreaPicker";
import { Button, Card, ErrorBox, cx, input, when } from "@/components/ui";
import {
  GARMENTS,
  LETTERING,
  PLACEMENTS,
  QUANTITIES,
  SCOPES,
  VARIETY,
  blankDirection,
  toInput,
  type Direction,
  type DirectionIn,
  type Preferences,
  type Starter,
} from "@/lib/directions";

const EQUIPMENT_KINDS = new Set(["equipment_category", "equipment_type"]);
const list = (s: string) =>
  s
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);

/** Recent artwork to tick as references (a direction's own, or a batch's). */
export function ReferencePicker({ value, onChange, projectId }: { value: string[]; onChange: (ids: string[]) => void; projectId?: string | null }) {
  const [q, setQ] = useState("");
  const page = useData(() => get<ArtworkPage>("/artwork", { q, limit: 24, collection: projectId || undefined }), [q, projectId]);
  const toggle = (id: string) => onChange(value.includes(id) ? value.filter((x) => x !== id) : [...value, id].slice(0, 12));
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
      <p className="text-[11px] text-mute">{value.length ? `${value.length} chosen. ` : ""}Used for mood and quality, never copied.</p>
    </div>
  );
}

/** Create or change a saved creative direction. */
export function DirectionEditor({ existing, start, onSaved, onCancel }: { existing: Direction | null; start?: Partial<DirectionIn>; onSaved: (d: Direction) => void; onCancel: () => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [d, setD] = useState<DirectionIn>(() => ({ ...blankDirection(), ...(existing ? toInput(existing) : {}), ...(start ?? {}) }));
  const [styles, setStyles] = useState(d.art_styles?.join(", ") ?? "");
  const [palette, setPalette] = useState(d.palette?.join(", ") ?? "");
  const [avoid, setAvoid] = useState(d.avoid?.join(", ") ?? "");
  const [showAreas, setShowAreas] = useState(false);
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
  const save = () =>
    act.run(async () => {
      const body = { ...d, actor: operator, art_styles: list(styles), palette: list(palette), avoid: list(avoid) };
      const r = existing ? await send<Direction>("PUT", `/creative-directions/${existing.id}`, body) : await send<Direction>("POST", "/creative-directions", body);
      onSaved(r);
    });
  const archive = () =>
    act.run(async () => {
      if (!existing) return;
      onSaved(await send<Direction>("POST", `/creative-directions/${existing.id}/archive`, { actor: operator, archived: true }));
    });
  return (
    <Card title={existing ? `Edit “${existing.name}”` : "New creative direction"}>
      <div className="space-y-3 text-sm" data-testid="direction-editor">
        <label className="block">
          Name
          <input value={d.name} onChange={(e) => setD({ ...d, name: e.target.value })} maxLength={80} className={`${input} mt-1 w-full`} aria-label="Direction name" placeholder="For example: Anime Gym Streetwear" />
        </label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            Artwork styles <span className="text-xs text-mute">(comma separated)</span>
            <input value={styles} onChange={(e) => setStyles(e.target.value)} className={`${input} mt-1 w-full`} aria-label="Artwork styles" placeholder="original anime-inspired illustration, bold linework" />
          </label>
          <label className="block">
            Slogan tone
            <input value={d.slogan_tone ?? ""} onChange={(e) => setD({ ...d, slogan_tone: e.target.value })} maxLength={300} className={`${input} mt-1 w-full`} aria-label="Slogan tone" placeholder="serious lifting slang with occasional humor" />
          </label>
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
            <input value={palette} onChange={(e) => setPalette(e.target.value)} className={`${input} mt-1 w-full`} aria-label="Colours" placeholder="bone white, crimson" />
          </label>
        </div>
        <label className="block">
          Avoid <span className="text-xs text-mute">(comma separated)</span>
          <input value={avoid} onChange={(e) => setAvoid(e.target.value)} className={`${input} mt-1 w-full`} aria-label="Avoid" placeholder="existing anime characters, copyrighted logos" />
        </label>
        <label className="block">
          Notes for every batch <span className="text-xs text-mute">(optional)</span>
          <textarea value={d.notes ?? ""} onChange={(e) => setD({ ...d, notes: e.target.value })} maxLength={600} rows={2} className={`${input} mt-1 w-full`} aria-label="Notes" />
        </label>
        <details className="rounded border border-line p-2">
          <summary className="cursor-pointer text-gold">References ({d.reference_artwork_ids?.length ?? 0})</summary>
          <div className="mt-2 space-y-2">
            <ReferencePicker value={(d.reference_artwork_ids ?? []) as string[]} onChange={(ids) => setD({ ...d, reference_artwork_ids: ids })} />
            <input value={d.reference_notes ?? ""} onChange={(e) => setD({ ...d, reference_notes: e.target.value })} maxLength={600} className={`${input} w-full`} placeholder="What to take from them (optional)" aria-label="Reference notes" />
          </div>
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
          <Button tone="gold" disabled={!operator || act.busy || (d.name ?? "").trim().length < 2} onClick={() => void save()}>
            {existing ? "Save changes" : "Save direction"}
          </Button>
          <Button onClick={onCancel}>Cancel</Button>
          {existing && (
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
            <p className="text-mute">Nothing learned yet. Use Favorite, Would wear this, Too generic and the other buttons beside results.</p>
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
                    {p.project_name ? ` · ${p.project_name}` : ""} · {when(p.created_at)}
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
                    Reset future-batch learning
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
