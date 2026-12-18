"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { assetUrl, get, send, type GenConfig, type Job, type Preview, type ProjectSummary, type StartedRun } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { AddToProject } from "@/components/AddToProject";
import { DirectionEditor, DirectionPicker, LearnedPreferences, ReferencePicker, useDirections } from "@/components/Directions";
import { Badge, Button, Card, ErrorBox, cx, input } from "@/components/ui";
import { KnowledgePicker, type KnowledgePicks } from "@/components/Critique";
import { ArtControls } from "@/components/ArtControls";
import { StyleStudio } from "@/components/StyleStudio";
import { asBlend, sameBlend, type Blend } from "@/lib/visualStyles";
import { QUALITY_MODES } from "@/lib/quality";
import { lookLine, sameControls } from "@/lib/artDirection";
import {
  ELEMENTS,
  QUANTITIES,
  SCOPES,
  SHIRT_COLORS,
  TAGS,
  VARIETY,
  toInput,
  tryOnUrl,
  type Composed,
  type Controls,
  type Direction,
  type DirectionIn,
  type ProjectCreative,
  type ResultCardData,
  type Results,
  type Scope,
  type SloganList,
  type StartWay,
  type Variety,
} from "@/lib/directions";

type Element = (typeof ELEMENTS)[number]["key"];

/** Work carried over from a result into the next batch. */
type Carry =
  | { start: "keep_slogan"; artworkId: string; title: string; slogan: string }
  | { start: "collection"; artworkId: string; title: string }
  | { start: "front_emblem"; artworkId: string; title: string }
  | { start: "combine"; picks: { artworkId: string; title: string; elements: Element[] }[] };

const WAYS: { key: StartWay; title: string; body: string }[] = [
  { key: "idea", title: "I have an idea", body: "Describe it; the direction fills in the rest." },
  { key: "references", title: "Use these references", body: "Pick artwork to match in mood and quality (never copied)." },
  { key: "surprise", title: "Surprise me", body: "Explore freely, but inside this direction." },
];

const RUNNING = new Set(["queued", "running"]);
const MAX_COMBINE = 4; // the most pieces one combination takes (ComposeRequest.combine)

export interface StudioUrl {
  direction: string | null;
  project: string | null;
  run: string | null;
}

/** Create from a saved creative direction: pick it, choose how to start, check the short
 * summary, generate, then refine each result's artwork and words separately. */
export function DirectionStudio({ url, onUrl, onScratch }: { url: StudioUrl; onUrl: (u: StudioUrl) => void; onScratch: () => void }) {
  const { operator } = useOperator();
  const { directions, starters, byId } = useDirections();
  const [editing, setEditing] = useState<{ existing: Direction | null; start?: Partial<DirectionIn> } | null>(null);
  const projectInfo = useData(() => (url.project ? get<ProjectCreative>(`/projects/${url.project}/creative`) : Promise.resolve(null)), [url.project]);
  // A project remembers its creative direction: opening the project's Create picks it.
  const directionId = url.direction ?? projectInfo.data?.direction?.id ?? null;
  // A direction archived after its run still opens from the run's link: load it by id.
  const missing = Boolean(directionId && directions.data && !byId.has(directionId) && projectInfo.data?.direction?.id !== directionId);
  const archived = useData(() => (missing && directionId ? get<Direction>(`/creative-directions/${directionId}`) : Promise.resolve(null)), [missing, directionId]);
  const direction = directionId
    ? (byId.get(directionId) ?? (projectInfo.data?.direction?.id === directionId ? projectInfo.data.direction : null) ?? (archived.data?.id === directionId ? archived.data : null))
    : null;
  const setDirection = (id: string | null) => onUrl({ ...url, direction: id });

  return (
    <div className="space-y-4" data-testid="direction-studio">
      <Card
        title="Creative direction"
        right={
          <button type="button" onClick={onScratch} className="text-xs text-gold hover:underline" data-testid="start-from-scratch">
            Start from scratch instead
          </button>
        }
      >
        {editing ? (
          <DirectionEditor
            existing={editing.existing}
            start={editing.start}
            onCancel={() => setEditing(null)}
            onSaved={(d) => {
              setEditing(null);
              void directions.reload();
              setDirection(d.status === "active" ? d.id : null);
            }}
          />
        ) : (
          <>
            <p className="mb-3 text-xs text-mute">A saved direction holds your styles, slogan tone, garments, references, things to avoid and equipment. Pick one to reuse it in one click.</p>
            <DirectionPicker
              directions={directions.data ?? []}
              starters={starters.data ?? []}
              selected={directionId}
              onPick={(d) => setDirection(d.id)}
              onNew={() => setEditing({ existing: null })}
              onEdit={(d) => setEditing({ existing: d })}
              onStarter={(s) => setEditing({ existing: null, start: s.direction as Partial<DirectionIn> })}
            />
            <ErrorBox error={directions.error} />
          </>
        )}
      </Card>
      {!operator && <p className="text-xs text-warn">Choose who you are at the bottom of the menu first.</p>}
      {direction && !editing && (
        <Brief key={direction.id} direction={direction} url={url} onUrl={onUrl} onEdit={() => setEditing({ existing: direction })} onDirectionSaved={() => void directions.reload()} />
      )}
    </div>
  );
}

function Brief({
  direction,
  url,
  onUrl,
  onEdit,
  onDirectionSaved,
}: {
  direction: Direction;
  url: StudioUrl;
  onUrl: (u: StudioUrl) => void;
  onEdit: () => void;
  onDirectionSaved: () => void;
}) {
  const { operator } = useOperator();
  // The look for this batch starts from the direction's and can change per batch.
  const [controls, setControls] = useState<Controls>(direction.controls);
  const [methods, setMethods] = useState<string[]>(direction.interpretations);
  const [lookOpen, setLookOpen] = useState(false);
  // Styles for this batch: null means "what applies here" (the direction's own, else the
  // project's, brand's or your last used), chosen by the server and shown from its answer.
  const [styles, setStyles] = useState<Blend | null>(null);
  const lookChanged = !sameControls(controls, direction.controls) || methods.join() !== direction.interpretations.join();
  const [way, setWay] = useState<StartWay>("surprise");
  const [idea, setIdea] = useState("");
  const [refs, setRefs] = useState<string[]>(direction.reference_artwork_ids);
  const [variety, setVariety] = useState<Variety>(direction.variety as Variety);
  const [quantity, setQuantity] = useState(direction.quantity);
  const [quality, setQuality] = useState<NonNullable<GenConfig["quality_mode"]>>("balanced");
  // "Show me concepts first" (ADR 0039): twelve directions are written and judged, the best
  // six wait on a concept board, and nothing is drawn until the person chooses.
  const [board, setBoard] = useState(false);
  const [carry, setCarry] = useState<Carry | null>(null);
  const [advanced, setAdvanced] = useState(false);
  const [artKnowledge, setArtKnowledge] = useState<KnowledgePicks | null>(null);
  const restore = (cfg: Record<string, unknown>) => {
    if (typeof cfg.quantity === "number" && cfg.quantity > 0) setQuantity(cfg.quantity);
    const ak = cfg.art_knowledge as Partial<KnowledgePicks> | null | undefined;
    setArtKnowledge(ak && (ak.pin?.length || ak.avoid?.length) ? { pin: ak.pin ?? [], avoid: ak.avoid ?? [] } : null);
    const q = QUALITY_MODES.find((m) => m.value === cfg.quality_mode);
    if (q) setQuality(q.value as typeof quality);
    setBoard(cfg.concept_board === true);
    const ad = cfg.art_direction as { controls?: Controls; interpretations?: string[] } | null | undefined;
    if (ad?.controls) setControls(ad.controls);
    if (ad?.interpretations) setMethods(ad.interpretations);
    const st = (cfg.art_direction as { styles?: unknown } | null | undefined)?.styles;
    // A run keeps exactly the styles it used, an emptied or avoid-only blend included.
    setStyles(st && typeof st === "object" ? asBlend(st) : null);
    const freedom = cfg.creative_freedom;
    if (freedom === 2) setVariety("close");
    else if (freedom === 3) setVariety("balanced");
    else if (freedom === 5) setVariety("explore");
  };
  const [composed, setComposed] = useState<Composed | null>(null);
  const [composeError, setComposeError] = useState<string | null>(null);
  const [edited, setEdited] = useState<string | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const projects = useData(() => get<ProjectSummary[]>("/projects", { status: "active" }), []);
  const act = useAction();
  const readyRef = useRef<HTMLDivElement>(null);
  const projectId = url.project;

  const request = useMemo(() => {
    const look = lookChanged ? { controls, interpretations: methods } : {};
    const chosen = styles ? { styles } : {};
    const base = { direction_id: direction.id, variety, quantity, project_id: projectId || null, actor: operator || null, ...look, ...chosen };
    // References chosen for the batch carry into its follow-ups.
    const carried = way === "references" ? { reference_ids: refs } : {};
    if (carry?.start === "keep_slogan") return { ...base, ...carried, start: "keep_slogan", artwork_id: carry.artworkId, slogan: carry.slogan };
    if (carry?.start === "collection") return { ...base, ...carried, start: "collection", artwork_id: carry.artworkId };
    if (carry?.start === "front_emblem") return { ...base, start: "front_emblem", artwork_id: carry.artworkId };
    if (carry?.start === "combine") return { ...base, start: "combine", combine: carry.picks.map((p) => ({ artwork_id: p.artworkId, elements: p.elements })) };
    if (way === "idea") return { ...base, start: "idea", idea };
    if (way === "references") return { ...base, start: "references", reference_ids: refs };
    return { ...base, start: "surprise" };
  }, [direction.id, variety, quantity, projectId, carry, way, idea, refs, lookChanged, controls, methods, operator, styles]);
  const key = JSON.stringify(request);
  // The composed brief belongs to one request; while a newer one is pending, nothing can be
  // generated from the old one, and a late answer to an old request is dropped.
  const [composedKey, setComposedKey] = useState<string | null>(null);
  const latest = useRef(key);
  latest.current = key;

  useEffect(() => {
    const t = setTimeout(() => {
      send<Composed>("POST", "/creative-directions/compose", request)
        .then((c) => {
          if (latest.current !== key) return;
          setComposed(c);
          setComposedKey(key);
          setComposeError(null);
          setEdited(null);
        })
        .catch((e: Error) => {
          if (latest.current !== key) return;
          setComposed(null);
          setComposedKey(null);
          setComposeError(e.message);
        });
    }, 300);
    return () => clearTimeout(t);
  }, [key]);

  const current = composed !== null && composedKey === key;
  const summary = edited ?? composed?.summary ?? "";
  const config = useMemo<GenConfig | null>(
    () =>
      composed && current
        ? ({
            ...composed.config,
            direction: summary,
            // A board needs the concept stage, which the quick mode skips.
            quality_mode: board && quality === "quick" ? "balanced" : quality,
            art_knowledge: artKnowledge,
            concept_board: board,
          } as GenConfig)
        : null,
    [composed, current, summary, quality, artKnowledge, board],
  );
  const cfgKey = JSON.stringify(config);
  const latestCfg = useRef(cfgKey);
  latestCfg.current = cfgKey;
  useEffect(() => {
    if (!config) return setPreview(null);
    setPreview(null);
    const t = setTimeout(() => {
      // Only the answer for the current settings counts; an older one is dropped.
      send<Preview>("POST", "/generation/preview", { config, preset_id: null, action: null })
        .then((p) => {
          if (latestCfg.current === cfgKey) setPreview(p);
        })
        .catch(() => {
          if (latestCfg.current === cfgKey) setPreview(null);
        });
    }, 400);
    return () => clearTimeout(t);
  }, [cfgKey]);

  const generate = () =>
    act.run(async () => {
      if (!config) return;
      const r = await send<StartedRun>("POST", "/generation/runs", { actor: operator, config, preset_id: null, action: null });
      setCarry(null);
      onUrl({ ...url, direction: direction.id, run: r.run.id });
      if (!r.job) act.setError(r.message);
    });

  const saveLook = () =>
    act.run(async () => {
      await send("PUT", `/creative-directions/${direction.id}`, { ...toInput(direction), actor: operator, controls, interpretations: methods });
      onDirectionSaved();
    });

  const saveStyles = () =>
    act.run(async () => {
      await send("PUT", `/creative-directions/${direction.id}`, { ...toInput(direction), actor: operator, style_blend: styles ?? {} });
      setStyles(null);
      onDirectionSaved();
    });
  const shownStyles = styles ?? asBlend(composed?.styles ?? {});
  const stylesSource = styles ? "request" : (composed?.styles_source ?? "none");
  const SOURCE_LABEL: Record<string, string> = {
    request: "this batch only",
    direction: "from the direction",
    project: "kept for this project",
    collection: "kept for this collection",
    brand: "the brand's styles",
    person: "your last used",
  };

  const carryOver = (c: Carry) => {
    setCarry(c);
    readyRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const blocked = preview?.blocked ?? false;

  return (
    <>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_420px]">
        <Card title={`Start with “${direction.name}”`}>
          <div className="space-y-4 text-sm" data-testid="direction-brief">
            {carry ? (
              <div className="rounded-md border border-gold/60 bg-gold/10 p-3" data-testid="carry">
                <div className="flex items-start justify-between gap-2">
                  <p>
                    {carry.start === "keep_slogan" && (
                      <>
                        Next batch keeps the slogan <strong>“{carry.slogan}”</strong> from “{carry.title}” and explores new artwork for it.
                      </>
                    )}
                    {carry.start === "collection" && <>Next batch builds a collection around “{carry.title}”: same world, different pieces.</>}
                    {carry.start === "front_emblem" && <>Next batch designs small front chest emblems that pair with “{carry.title}” on the back: one motif, simplified, same palette and line quality.</>}
                    {carry.start === "combine" && <>Next batch combines {carry.picks.map((p) => `${p.elements.map((e) => ELEMENTS.find((x) => x.key === e)?.label.toLowerCase()).join(" + ")} from “${p.title}”`).join("; ")}.</>}
                  </p>
                  <button type="button" className="shrink-0 text-xs text-mute hover:text-gold" onClick={() => setCarry(null)}>
                    Cancel
                  </button>
                </div>
                <p className="mt-1 text-[11px] text-mute">The direction, references and settings below carry over automatically.</p>
              </div>
            ) : (
              <>
                <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="How do you want to start?">
                  {WAYS.map((w) => (
                    <button
                      key={w.key}
                      type="button"
                      role="radio"
                      aria-checked={way === w.key}
                      onClick={() => setWay(w.key)}
                      data-testid={`way-${w.key}`}
                      className={cx("rounded-lg border p-3 text-left", way === w.key ? "border-gold bg-gold/10" : "border-line bg-panel hover:border-gold/60")}
                    >
                      <div className={cx("font-semibold", way === w.key ? "text-gold-hi" : "text-text")}>{w.title}</div>
                      <p className="mt-1 text-xs text-mute">{w.body}</p>
                    </button>
                  ))}
                </div>
                {way === "idea" && (
                  <textarea
                    value={idea}
                    onChange={(e) => setIdea(e.target.value)}
                    maxLength={800}
                    rows={3}
                    className={`${input} w-full`}
                    aria-label="Your idea"
                    placeholder="For example: a lifter mid-deadlift with a glowing aura, back print"
                  />
                )}
                {way === "references" && <ReferencePicker value={refs} onChange={setRefs} />}
              </>
            )}

            <div className="rounded-md border border-line" data-testid="batch-look">
              <button type="button" className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm" onClick={() => setLookOpen(!lookOpen)} aria-expanded={lookOpen}>
                <span>
                  <span className="text-gold">{lookOpen ? "▾" : "▸"} Look</span> <span className="text-xs text-mute">{lookLine(controls) || "Symbolic"}</span>
                </span>
                {lookChanged && <Badge tone="gold">this batch only</Badge>}
              </button>
              {lookOpen && (
                <div className="space-y-2 border-t border-line p-3">
                  <ArtControls value={controls} onChange={setControls} methods={methods} onMethods={setMethods} />
                  {lookChanged && (
                    <div className="flex flex-wrap gap-2 text-xs">
                      <Button small onClick={() => void saveLook()} disabled={!operator || act.busy}>
                        Save as “{direction.name}” default
                      </Button>
                      <button
                        type="button"
                        className="text-mute hover:text-gold"
                        onClick={() => {
                          setControls(direction.controls);
                          setMethods(direction.interpretations);
                        }}
                      >
                        Back to the direction&apos;s look
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>

            <StyleStudio
              testId="batch-styles"
              title="Styles"
              value={shownStyles}
              onChange={setStyles}
              badge={SOURCE_LABEL[stylesSource] ? <Badge tone={stylesSource === "request" ? "gold" : "plain"}>{SOURCE_LABEL[stylesSource]}</Badge> : undefined}
              context={{ directionId: direction.id, projectId: projectId || null, text: way === "idea" ? idea : "", controls: controls as Record<string, unknown>, garments: direction.garments, placement: direction.placement }}
              footer={
                styles !== null && (
                  <div className="flex flex-wrap gap-2 text-xs">
                    {!sameBlend(styles, asBlend(direction.style_blend)) && (
                      <Button small onClick={() => void saveStyles()} disabled={!operator || act.busy}>
                        Save as “{direction.name}” default
                      </Button>
                    )}
                    <button type="button" className="text-mute hover:text-gold" onClick={() => setStyles(null)}>
                      Back to the usual styles
                    </button>
                  </div>
                )
              }
            />

            <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_auto]">
              <fieldset>
                <legend className="text-sm text-text">Stay close or explore further?</legend>
                <div className="mt-1 inline-flex overflow-hidden rounded-md border border-line" role="radiogroup" aria-label="Variety">
                  {VARIETY.map((v) => (
                    <button
                      key={v.key}
                      type="button"
                      role="radio"
                      aria-checked={variety === v.key}
                      onClick={() => setVariety(v.key)}
                      title={v.hint}
                      data-testid={`variety-${v.key}`}
                      className={cx("px-3 py-1.5 text-xs", variety === v.key ? "bg-gold/20 text-gold-hi" : "text-mute hover:text-gold")}
                    >
                      {v.label}
                    </button>
                  ))}
                </div>
                <p className="mt-1 text-[11px] text-mute">{VARIETY.find((v) => v.key === variety)?.hint}</p>
              </fieldset>
              <label className="block text-sm">
                How many
                <select value={quantity} onChange={(e) => setQuantity(Number(e.target.value))} className={`${input} mt-1 w-full`} aria-label="How many">
                  {QUANTITIES.map((n) => (
                    <option key={n} value={n}>
                      {n} {n === 4 ? "(four interpretations)" : ""}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <label className="flex items-start gap-2 rounded-md border border-line p-2 text-sm" data-testid="concept-board-toggle">
              <input type="checkbox" className="mt-1" checked={board} onChange={(e) => setBoard(e.target.checked)} />
              <span>
                Show me concepts first
                <span className="block text-xs text-mute">
                  Twelve different directions are written and judged; you see the best six with what each means and who it is for, and choose, combine, explore or refine them before anything is drawn. Costs two or three AI calls, no images.
                </span>
              </span>
            </label>

            <label className="block text-sm">
              Keep the results in a project <span className="text-xs text-mute">(remembers this direction and your picks)</span>
              <select value={projectId ?? ""} onChange={(e) => onUrl({ ...url, direction: direction.id, project: e.target.value || null })} className={`${input} mt-1 w-full`} aria-label="Project">
                <option value="">No, keep them in the Library</option>
                {projects.data?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>

            <div className="rounded-md border border-line">
              <button type="button" className="w-full px-3 py-2 text-left text-sm text-gold hover:underline" onClick={() => setAdvanced(!advanced)} aria-expanded={advanced}>
                {advanced ? "▾" : "▸"} Advanced
              </button>
              {advanced && (
                <div className="space-y-3 border-t border-line p-3 text-xs" data-testid="direction-advanced">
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
                  <div className="text-sm">
                    Art direction
                    <KnowledgePicker value={artKnowledge} onChange={setArtKnowledge} />
                  </div>
                  <p>
                    Styles, garments, slogan tone, references, things to avoid and equipment live in the direction.{" "}
                    <button type="button" className="text-gold hover:underline" onClick={onEdit}>
                      Edit “{direction.name}”
                    </button>
                  </p>
                  <LearnedPreferences compact />
                  <p className="text-mute">
                    Every model and run setting is in{" "}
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

        <div ref={readyRef}>
          <Card title="What will be made">
            <div className="space-y-2 text-sm" data-testid="direction-summary">
              <ErrorBox error={composeError} />
              <textarea
                value={summary}
                onChange={(e) => setEdited(e.target.value)}
                maxLength={1500}
                rows={12}
                className={`${input} w-full text-xs leading-relaxed`}
                aria-label="Summary of the brief"
                disabled={!composed}
              />
              <p className="text-[11px] text-mute">
                {edited !== null ? (
                  <>
                    You changed this summary; it is used as written.{" "}
                    <button type="button" className="text-gold hover:underline" onClick={() => setEdited(null)}>
                      Back to automatic
                    </button>
                  </>
                ) : (
                  "Edit anything here before generating. It is what the factory reads."
                )}
              </p>
              {current && (composed?.learned ?? []).length > 0 && (
                <div className="rounded border border-line p-2 text-[11px]" data-testid="learned-feedback">
                  <p className="text-mute">From your quick feedback, every stage also reads:</p>
                  <ul className="mt-1 space-y-0.5">
                    {(composed?.learned ?? []).map((l) => (
                      <li key={l.tag}>
                        <span className="text-gold">{l.label}</span>
                        {l.count > 1 ? ` ×${l.count}` : ""} <span className="text-mute">({l.scopes.map((sc) => SCOPES.find((x) => x.key === sc)?.label ?? sc).join(", ")})</span>: {l.guidance}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {preview?.conflicts.map((c, i) => (
                <p key={i} className={cx("rounded border px-2 py-1 text-xs", preview.blocked ? "border-bad/60 text-bad" : "border-warn/60 text-warn")}>
                  {String(c.message ?? c.kind)}
                </p>
              ))}
              <ErrorBox error={act.error} />
              <Button tone="gold" disabled={!operator || !config || !preview || act.busy || blocked || summary.trim().length === 0} onClick={() => void generate()}>
                {blocked ? "Can't generate with these settings" : board ? "Write concepts to choose from" : `Generate ${quantity}`}
              </Button>
              <p className="text-[11px] text-mute">{preview ? `Up to ${preview.estimated_calls} AI calls on your Claude and ChatGPT plans. ` : ""}Never a paid API.</p>
            </div>
          </Card>
        </div>
      </div>
      {url.run && <RunResults key={url.run} runId={url.run} direction={direction} projectId={projectId} onCarry={carryOver} onSettings={restore} />}
    </>
  );
}

function RunResults({ runId, direction, projectId, onCarry, onSettings }: { runId: string; direction: Direction; projectId: string | null; onCarry: (c: Carry) => void; onSettings: (cfg: Record<string, unknown>) => void }) {
  const { operator } = useOperator();
  const [scope, setScope] = useState<Scope>(projectId ? "project" : "direction");
  const [picks, setPicks] = useState<Record<string, Element[]>>({});
  const [running, setRunning] = useState(true);
  const res = useData(
    () => get<Results>(`/creative-directions/runs/${runId}/results`, { actor: operator || undefined, direction_id: direction.id || undefined }),
    [runId, operator, direction.id],
    running ? 5000 : 0,
  );
  useEffect(() => {
    if (res.data) setRunning(RUNNING.has(res.data.status));
  }, [res.data?.status]);
  // Reopening a run picks up its settings, so the next step carries them over.
  const restored = useRef(false);
  useEffect(() => {
    if (!res.data || restored.current) return;
    restored.current = true;
    onSettings(res.data.config ?? {});
  }, [res.data]);
  const project = res.data?.project_id ?? projectId;
  const picked = Object.entries(picks).filter(([, els]) => els.length);
  const titles = new Map((res.data?.results ?? []).map((r) => [r.artwork_id, r.title]));

  return (
    <Card
      title="Results"
      right={
        <span className="flex items-center gap-2 text-xs">
          {res.data && <Badge tone={running ? "gold" : res.data.status === "done" ? "ok" : "warn"}>{running ? "making…" : res.data.status}</Badge>}
          <Link href={`/generate?run=${runId}`} className="text-gold hover:underline">
            Run details
          </Link>
        </span>
      }
    >
      <div className="space-y-3" data-testid="direction-results">
        <ErrorBox error={res.error} />
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-mute">Feedback applies to:</span>
          {SCOPES.map((s) => (
            <label key={s.key} title={s.hint} className={cx("flex items-center gap-1", s.key === "project" && !project && "opacity-50")}>
              <input type="radio" name={`scope-${runId}`} checked={scope === s.key} disabled={s.key === "project" && !project} onChange={() => setScope(s.key)} />
              {s.key === "direction" ? `“${direction.name}”` : s.label}
            </label>
          ))}
        </div>
        {res.data?.board_id && (
          <p className="rounded border border-gold/50 p-2 text-sm" data-testid="board-ready">
            Your concepts are ready to choose from.{" "}
            <Link href={`/concepts?id=${res.data.board_id}`} className="text-gold hover:underline">
              Open the concept board
            </Link>
          </p>
        )}
        {res.data && res.data.results.length === 0 && !res.data.board_id && (
          <div className="text-sm text-mute">
            <p>{running ? "Working on it. Results appear here as each piece is finished." : "This run made no artwork."}</p>
            {!running && res.data.failure_reason && (
              <p className="mt-1 text-warn" data-testid="run-failure">
                Why: {res.data.failure_reason}
              </p>
            )}
          </div>
        )}
        <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-4">
          {res.data?.results.map((r) => (
            <ResultCard
              key={r.artwork_id}
              r={r}
              direction={direction}
              projectId={project}
              scope={scope}
              picked={picks[r.artwork_id] ?? []}
              full={picked.length >= MAX_COMBINE && !(picks[r.artwork_id]?.length)}
              onPick={(els) => setPicks({ ...picks, [r.artwork_id]: els })}
              onCarry={onCarry}
              onChanged={() => void res.reload()}
              pairWith={((res.data?.config ?? {}) as { art_direction?: { pair_with?: string | null } }).art_direction?.pair_with ?? null}
              pairSlogan={{ text: res.data?.pair_slogan ?? "", chosen: !!res.data?.pair_slogan_chosen }}
            />
          ))}
        </div>
        {picked.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 rounded-md border border-gold/50 p-2 text-xs" data-testid="combine-bar">
            <span>
              Combine {picked.length} piece{picked.length > 1 ? "s" : ""}:{" "}
              {picked.map(([id, els]) => `${els.map((e) => ELEMENTS.find((x) => x.key === e)?.label.toLowerCase()).join(" + ")} from “${titles.get(id) ?? "?"}”`).join("; ")}
            </span>
            <Button
              small
              tone="gold"
              disabled={picked.length < 2}
              onClick={() => {
                onCarry({ start: "combine", picks: picked.map(([id, els]) => ({ artworkId: id, title: titles.get(id) ?? "", elements: els })) });
                setPicks({});
              }}
            >
              {picked.length < 2 ? "Pick from one more piece" : "Combine selected"}
            </Button>
            <button type="button" className="text-mute hover:text-gold" onClick={() => setPicks({})}>
              Clear
            </button>
          </div>
        )}
        {(res.data?.other_outputs ?? 0) > 0 && <p className="text-xs text-mute">{res.data?.other_outputs} written ideas from this run are in the Library.</p>}
      </div>
    </Card>
  );
}

function ResultCard({
  r,
  direction,
  projectId,
  scope,
  picked,
  full,
  onPick,
  onCarry,
  onChanged,
  pairWith,
  pairSlogan,
}: {
  r: ResultCardData;
  direction: Direction;
  projectId: string | null;
  scope: Scope;
  picked: Element[];
  full: boolean;
  onPick: (els: Element[]) => void;
  onCarry: (c: Carry) => void;
  onChanged: () => void;
  /** This result is a front emblem made for that back artwork. */
  pairWith: string | null;
  /** That back artwork's slogan: on a paired try-on the headline goes on its side. */
  pairSlogan: { text: string; chosen: boolean };
}) {
  const { operator } = useOperator();
  const act = useAction();
  const [tags, setTags] = useState(r.tags);
  const [moreFeedback, setMoreFeedback] = useState(false);
  const [slogans, setSlogans] = useState(false);
  const [garment, setGarment] = useState(false);
  const [combine, setCombine] = useState(false);
  const [inProject, setInProject] = useState(r.in_project);
  useEffect(() => setTags(r.tags), [JSON.stringify(r.tags)]);
  useEffect(() => setInProject(r.in_project), [r.in_project]);
  const held = r.state === "quarantined";
  const tryOn = (color?: string) =>
    tryOnUrl({
      artworkId: r.artwork_id,
      title: r.title,
      // A paired emblem puts the words on its back piece, so they are that piece's words.
      slogan: pairWith && pairSlogan.text ? pairSlogan.text : r.slogan,
      sloganChosen: pairWith && pairSlogan.text ? pairSlogan.chosen : r.slogan_chosen,
      placement: direction.placement,
      lettering: direction.lettering,
      projectId,
      color,
      typeLayout: direction.type_layout,
      pairWith,
    });

  const react = (tag: string) =>
    act.run(async () => {
      const on = !(tag in tags);
      const out = await send<{ tags: Record<string, string> }>("POST", `/artwork/${r.artwork_id}/reactions`, {
        actor: operator,
        tag,
        on,
        scope,
        project_id: projectId,
        // The direction is the context (like the project); stored only with "This direction".
        direction_id: direction.id ?? null,
      });
      setTags(out.tags);
    });
  const addToProject = () =>
    act.run(async () => {
      await send("POST", `/projects/${projectId}/members`, { actor: operator, items: [{ kind: "artwork", id: r.artwork_id }] });
      setInProject(true);
    });

  return (
    <div className="flex flex-col rounded-lg border border-line bg-panel p-2" data-testid="result-card">
      <Link href={`/artwork?id=${r.artwork_id}`} className="block">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {r.thumbnail ? <img src={assetUrl(r.thumbnail)} alt={r.title} className="art-surface aspect-square w-full rounded object-contain" /> : <div className="aspect-square w-full rounded bg-ink" />}
      </Link>
      <div className="mt-2 flex items-start justify-between gap-2">
        <Link href={`/artwork?id=${r.artwork_id}`} className="text-sm font-semibold hover:text-gold">
          {r.title}
        </Link>
        {held && <Badge tone="warn">held</Badge>}
      </div>
      <p className="mt-1 text-xs" data-testid="result-slogan">
        {r.slogan ? (
          <>
            <span className="text-mute">Slogan:</span> “{r.slogan}” {r.slogan_chosen && <Badge tone="ok">chosen</Badge>}
          </>
        ) : (
          <span className="text-mute">No slogan yet.</span>
        )}
      </p>

      <div className="mt-2 flex flex-wrap gap-1" aria-label="Quick feedback">
        {TAGS.filter((t) => t.first || moreFeedback || t.key in tags).map((t) => {
          const on = t.key in tags;
          return (
            <button
              key={t.key}
              type="button"
              aria-pressed={on}
              disabled={!operator || act.busy}
              onClick={() => void react(t.key)}
              title={on ? `Given for ${SCOPES.find((s) => s.key === tags[t.key])?.label.toLowerCase()}` : undefined}
              className={cx(
                "rounded-full border px-2 py-0.5 text-[11px]",
                on ? (t.good ? "border-ok bg-ok/15 text-ok" : "border-warn bg-warn/15 text-warn") : "border-line text-mute hover:border-gold/60",
              )}
            >
              {t.label}
            </button>
          );
        })}
        <button type="button" className="px-1 text-[11px] text-mute hover:text-gold" onClick={() => setMoreFeedback(!moreFeedback)} aria-expanded={moreFeedback}>
          {moreFeedback ? "Less" : "More feedback…"}
        </button>
      </div>

      <div className="mt-2 grid grid-cols-2 gap-1 text-xs" data-testid="result-actions">
        <button type="button" className="rounded border border-line px-2 py-1 text-left hover:border-gold" onClick={() => setSlogans(!slogans)} aria-expanded={slogans}>
          Keep artwork, try new slogans
        </button>
        <button
          type="button"
          className="rounded border border-line px-2 py-1 text-left hover:border-gold disabled:opacity-50"
          disabled={!r.slogan}
          title={r.slogan ? undefined : "Write or choose a slogan first"}
          onClick={() => onCarry({ start: "keep_slogan", artworkId: r.artwork_id, title: r.title, slogan: r.slogan })}
        >
          Keep slogan, explore artwork
        </button>
        <button type="button" className="rounded border border-line px-2 py-1 text-left hover:border-gold" onClick={() => setGarment(!garment)} aria-expanded={garment}>
          Change garment
        </button>
        <Link href={tryOn()} className="rounded border border-line px-2 py-1 hover:border-gold" data-testid="try-on">
          Try on a shirt
        </Link>
        {projectId ? (
          <button type="button" className="rounded border border-line px-2 py-1 text-left hover:border-gold disabled:opacity-60" disabled={inProject || held || act.busy} onClick={() => void addToProject()}>
            {inProject ? "In the project ✓" : "Add to project"}
          </button>
        ) : held ? (
          <span className="rounded border border-line px-2 py-1 text-mute" title="Held by an exclusion: release it in the Library first">
            Held, not addable
          </span>
        ) : (
          <div className="rounded border border-line px-2 py-1">
            <AddToProject kind="artwork" id={r.artwork_id} title={r.title} />
          </div>
        )}
        <button type="button" className="rounded border border-line px-2 py-1 text-left hover:border-gold" onClick={() => onCarry({ start: "collection", artworkId: r.artwork_id, title: r.title })}>
          Build a collection
        </button>
        {!pairWith && direction.placement !== "artwork_only" && (
          <button
            type="button"
            className="col-span-2 rounded border border-line px-2 py-1 text-left hover:border-gold"
            onClick={() => onCarry({ start: "front_emblem", artworkId: r.artwork_id, title: r.title })}
            data-testid="make-emblem"
          >
            Make a matching front emblem
          </button>
        )}
      </div>
      <button type="button" className="mt-1 text-left text-[11px] text-mute hover:text-gold" onClick={() => setCombine(!combine)} aria-expanded={combine}>
        {combine ? "▾" : "▸"} Pick elements to combine{picked.length ? ` (${picked.length})` : ""}
      </button>
      {combine && (
        <div className="mt-1 flex flex-wrap gap-1">
          {ELEMENTS.map((e) => {
            const on = picked.includes(e.key);
            return (
              <button
                key={e.key}
                type="button"
                aria-pressed={on}
                disabled={full && !on}
                title={full && !on ? `Combine takes up to ${MAX_COMBINE} pieces` : undefined}
                onClick={() => onPick(on ? picked.filter((x) => x !== e.key) : [...picked, e.key])}
                className={cx("rounded border px-1.5 py-0.5 text-[11px]", on ? "border-gold bg-gold/10 text-gold" : "border-line text-mute")}
              >
                {e.label}
              </button>
            );
          })}
        </div>
      )}
      {garment && (
        <div className="mt-2 space-y-1 rounded border border-line p-2 text-xs" data-testid="garment-menu">
          <p className="text-mute">Oversized drop-shoulder tee:</p>
          <div className="flex flex-wrap gap-2">
            {SHIRT_COLORS.map((c) => (
              <Link key={c.key} href={tryOn(c.key)} className="text-gold hover:underline">
                {c.label}
              </Link>
            ))}
          </div>
          <p>
            <Link href={`/artwork?id=${r.artwork_id}#products`} className="text-gold hover:underline">
              Hoodie or other product print files
            </Link>{" "}
            <span className="text-mute">(hoodie try-on isn&apos;t built yet)</span>
          </p>
          <p>
            <Link href={`/studio?artwork=${r.artwork_id}&step=place${projectId ? `&project=${projectId}` : ""}`} className="text-gold hover:underline">
              Hat or tumbler layout
            </Link>
          </p>
        </div>
      )}
      {slogans && <Slogans artworkId={r.artwork_id} directionId={direction.id} projectId={projectId} onChanged={onChanged} />}
      <ErrorBox error={act.error} />
    </div>
  );
}

function Slogans({ artworkId, directionId, projectId, onChanged }: { artworkId: string; directionId: string; projectId: string | null; onChanged: () => void }) {
  const { operator } = useOperator();
  const list = useData(() => get<SloganList>(`/artwork/${artworkId}/slogans`, { project_id: projectId ?? undefined }), [artworkId, projectId]);
  const act = useAction();
  const [own, setOwn] = useState("");
  const [note, setNote] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const writing = job?.state === "running";
  useEffect(() => {
    if (!writing) return;
    const t = setInterval(() => {
      void get<Job[]>("/jobs").then((all) => {
        const mine = all.find((j) => j.id === job?.id);
        if (mine && mine.state !== "running") {
          setJob(mine);
          void list.reload();
          onChanged();
        }
      });
    }, 3000);
    return () => clearInterval(t);
  }, [writing, job?.id]);

  const choose = (id: string) =>
    act.run(async () => {
      list.setData(await send<SloganList>("POST", `/artwork/${artworkId}/slogans/${id}/choose`, { actor: operator, project_id: projectId }));
      onChanged();
    });
  const add = () =>
    act.run(async () => {
      list.setData(await send<SloganList>("POST", `/artwork/${artworkId}/slogans`, { actor: operator, text: own.trim(), project_id: projectId, choose: true }));
      setOwn("");
      onChanged();
    });
  const write = () =>
    act.run(async () => {
      setJob(await send<Job>("POST", `/artwork/${artworkId}/slogans/write`, { actor: operator, count: 6, direction_id: directionId, project_id: projectId, note: note.trim() }));
    });

  return (
    <div className="mt-2 space-y-2 rounded border border-gold/40 p-2 text-xs" data-testid="slogan-panel">
      <p className="text-mute">The artwork stays exactly as it is. Choose the words that go with it.</p>
      <ErrorBox error={list.error ?? act.error} />
      <ul className="space-y-1">
        {list.data?.slogans.map((s) => (
          <li key={s.id} className="flex items-start gap-2">
            <button
              type="button"
              aria-pressed={s.chosen}
              disabled={s.chosen || act.busy || !operator}
              onClick={() => void choose(s.id)}
              className={cx("shrink-0 rounded border px-1.5", s.chosen ? "border-ok text-ok" : "border-line hover:border-gold")}
            >
              {s.chosen ? "✓ chosen" : "Use this"}
            </button>
            <span>
              “{s.text}”{s.why && <span className="text-mute"> {s.why}</span>}
            </span>
          </li>
        ))}
      </ul>
      <div className="flex gap-1">
        <input value={own} onChange={(e) => setOwn(e.target.value)} maxLength={80} placeholder="Or write your own" className={`${input} min-w-0 flex-1 text-xs`} aria-label="Your own slogan" />
        <Button small disabled={!own.trim() || act.busy || !operator} onClick={() => void add()}>
          Use it
        </Button>
      </div>
      <div className="flex gap-1">
        <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} placeholder="Steer the new lines (optional)" className={`${input} min-w-0 flex-1 text-xs`} aria-label="Steer the new slogans" />
        <Button small tone="gold" disabled={writing || act.busy || !operator} onClick={() => void write()}>
          {writing ? "Writing…" : "Write 6 more"}
        </Button>
      </div>
      {job && job.state !== "running" && job.state !== "finished" && <p className="text-warn">Slogan writing {job.state}. {job.log_tail.slice(-1)[0] ?? ""}</p>}
      <p className="text-[11px] text-mute">One text call on your Claude plan; no new images.</p>
    </div>
  );
}

/** On a project's overview: its creative direction, the slogans picked for its artwork and its
 * saved try-ons, with one click back into Create where it left off. */
export function ProjectDirectionCard({ projectId }: { projectId: string }) {
  const { operator } = useOperator();
  const info = useData(() => get<ProjectCreative>(`/projects/${projectId}/creative`), [projectId]);
  const { directions } = useDirections();
  const act = useAction();
  const d = info.data?.direction ?? null;
  const change = (id: string) =>
    act.run(async () => {
      await send("PUT", `/projects/${projectId}/direction`, { actor: operator, direction_id: id || null });
      await info.reload();
    });
  const cont = new URLSearchParams({ project: projectId });
  if (d) cont.set("direction", d.id);
  if (info.data?.last_run_id) cont.set("run", info.data.last_run_id);
  return (
    <Card
      title="Creative direction"
      right={
        <Link href={`/create?${cont}`} className="text-xs text-gold hover:underline" data-testid="project-continue">
          {d ? "Continue creating →" : "Create with a direction →"}
        </Link>
      }
    >
      <div className="space-y-3 text-sm" data-testid="project-direction">
        <ErrorBox error={info.error ?? act.error} />
        <select value={d?.id ?? ""} onChange={(e) => void change(e.target.value)} disabled={!operator || act.busy} className={`${input} w-full`} aria-label="Project creative direction">
          <option value="">No creative direction</option>
          {(directions.data ?? []).map((x) => (
            <option key={x.id} value={x.id}>
              {x.name}
            </option>
          ))}
        </select>
        {d && <p className="text-xs text-mute">{[d.art_styles.join(", "), d.slogan_tone, d.equipment_name ? `Equipment: ${d.equipment_name}` : ""].filter(Boolean).join(" · ")}</p>}
        {(info.data?.slogans.length ?? 0) > 0 && (
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-gold">Chosen slogans</h3>
            <ul className="mt-1 space-y-0.5 text-xs" data-testid="project-slogans">
              {info.data?.slogans.map((s) => (
                <li key={s.artwork_id}>
                  <Link href={`/artwork?id=${s.artwork_id}`} className="text-mute hover:text-gold">
                    {s.artwork_title}
                  </Link>
                  : “{s.text}”
                </li>
              ))}
            </ul>
          </div>
        )}
        {(info.data?.showcases.length ?? 0) > 0 && (
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-[0.14em] text-gold">Shirt try-ons</h3>
            <div className="mt-1 grid grid-cols-3 gap-1.5" data-testid="project-showcases">
              {info.data?.showcases.map((s) => (
                <Link key={s.id} href={`/showcase?id=${s.id}`} className="block text-[11px] text-mute hover:text-gold" title={s.name}>
                  {s.showcase_asset_id ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={assetUrl(s.showcase_asset_id)} alt={s.name} className="aspect-square w-full rounded border border-line object-cover" />
                  ) : (
                    <div className="flex aspect-square items-center justify-center rounded border border-line">tee</div>
                  )}
                  <span className="line-clamp-1">{s.name}</span>
                </Link>
              ))}
            </div>
          </div>
        )}
        <LearnedPreferences projectId={projectId} compact />
      </div>
    </Card>
  );
}
