"use client";

import Link from "next/link";
import { AddToProject } from "@/components/AddToProject";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { assetUrl, get, send, type ArtworkPage, type Job } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, Loading, cx, input, when } from "@/components/ui";
import { RunningJob, useJobs } from "@/components/Jobs";
import { AreaEditor } from "@/components/studio/AreaEditor";
import { Arranger } from "@/components/studio/Arranger";
import { LayerEditor } from "@/components/studio/LayerEditor";
import { StyleStudio } from "@/components/StyleStudio";
import { EMPTY_BLEND, asBlend, isEmpty, loadLibrary, type Blend } from "@/lib/visualStyles";
import {
  ACTION_LABEL,
  EMPTY_CONTROLS,
  HOW_LABEL,
  uploadReference,
  type Action,
  type Arrangement,
  type Controls,
  type Design,
  type How,
  type Layout,
  type Preview,
  type ProductKey,
  type ProductOptions,
  type Reference,
  type Role,
  type StudioCapabilities,
  type Version,
} from "@/lib/studio";

const pretty = (s: string) => s.replaceAll("_", " ");
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
const label = "text-[11px] uppercase tracking-[0.14em] text-gold";

function howTone(h: How) {
  return h === "direct" ? "ok" : h === "local" ? "gold" : h === "prompt" ? "plain" : "bad";
}

function Img({ id, alt, className }: { id: string; alt: string; className?: string }) {
  return <img src={assetUrl(id)} alt={alt} className={cx("art-surface object-contain", className)} />;
}

/** Versions as a tree: each version under the one it was made from. */
function ordered(versions: Version[]): { v: Version; depth: number }[] {
  const kids = new Map<string | null, Version[]>();
  for (const v of versions) {
    const k = v.parent_version_id;
    kids.set(k, [...(kids.get(k) ?? []), v]);
  }
  const out: { v: Version; depth: number }[] = [];
  const walk = (parent: string | null, depth: number) => {
    for (const v of kids.get(parent) ?? []) {
      out.push({ v, depth });
      walk(v.id, depth + 1);
    }
  };
  walk(null, 0);
  return out;
}

// ---- left: source, references, versions --------------------------------------------------

function ReferenceRow({ r, roles, onSaved }: { r: Reference; roles: Role[]; onSaved: (d: Design) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [strength, setStrength] = useState(r.strength);
  useEffect(() => setStrength(r.strength), [r.strength]);
  const save = (body: Partial<Reference>) =>
    act.run(async () => onSaved(await send<Design>("PUT", `/studio/references/${r.id}`, { actor: operator, ...body })));
  return (
    <li className={cx("rounded-md border border-line p-2", !r.active && "opacity-50")}>
      <div className="flex gap-2">
        <Img id={r.asset_id} alt={r.label} className="h-14 w-14 shrink-0 rounded" />
        <div className="min-w-0 flex-1 space-y-1">
          <div className="truncate text-xs" title={r.label}>
            {r.artwork_id ? <Link href={`/artwork?id=${r.artwork_id}`} className="hover:text-gold">{r.label}</Link> : r.label}
          </div>
          <select
            aria-label="Reference role"
            value={r.role}
            disabled={!operator || act.busy}
            onChange={(e) => save({ role: e.target.value as Role })}
            className={cx(input, "w-full py-0.5 text-xs")}
          >
            {roles.map((x) => (
              <option key={x} value={x}>
                {x}
              </option>
            ))}
          </select>
          <label className="flex items-center gap-2 text-[11px] text-mute">
            <input
              type="range"
              min={0}
              max={100}
              step={5}
              value={strength}
              aria-label="Reference strength"
              disabled={!operator || act.busy}
              onChange={(e) => setStrength(Number(e.target.value))}
              onPointerUp={() => strength !== r.strength && save({ strength })}
              onKeyUp={() => strength !== r.strength && save({ strength })}
              className="flex-1 accent-[var(--color-gold)]"
            />
            <span className="w-8 text-right">{strength}%</span>
          </label>
        </div>
      </div>
      <div className="mt-1 flex justify-end">
        <Button small tone="ghost" disabled={!operator || act.busy} onClick={() => save({ active: !r.active })}>
          {r.active ? "Don't use" : "Use again"}
        </Button>
      </div>
      <ErrorBox error={act.error} />
    </li>
  );
}

function AddReference({ design, roles, onSaved }: { design: Design; roles: Role[]; onSaved: (d: Design) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [role, setRole] = useState<Role>("style");
  const [strength, setStrength] = useState(60);
  const [q, setQ] = useState("");
  const found = useData(() => (q.trim().length >= 2 ? get<ArtworkPage>("/artwork", { q, limit: 8 }) : Promise.resolve(null)), [q]);
  const file = useRef<HTMLInputElement>(null);
  const active = design.references.filter((r) => r.active).length;
  return (
    <div className="space-y-2 rounded-md border border-dashed border-line p-2">
      <div className="flex gap-2">
        <select value={role} onChange={(e) => setRole(e.target.value as Role)} className={cx(input, "flex-1 text-xs")} aria-label="Role of the new reference">
          {roles.map((x) => (
            <option key={x} value={x}>
              as {x}
            </option>
          ))}
        </select>
        <input type="number" min={0} max={100} step={5} value={strength} onChange={(e) => setStrength(Number(e.target.value))} className={cx(input, "w-16 text-xs")} aria-label="Strength of the new reference" />
      </div>
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find library artwork…" className={cx(input, "w-full text-xs")} />
      {found.data && (
        <ul className="max-h-48 space-y-1 overflow-auto">
          {found.data.items.map((a) => (
            <li key={a.id}>
              <button
                className="flex w-full items-center gap-2 rounded p-1 text-left text-xs hover:bg-coal disabled:opacity-40"
                disabled={!operator || act.busy}
                onClick={() =>
                  act.run(async () => {
                    onSaved(await send<Design>("POST", `/studio/designs/${design.id}/references`, { actor: operator, artwork_id: a.id, role, strength }));
                    setQ("");
                  })
                }
              >
                <Img id={a.thumbnail_asset_id ?? a.master_asset_id} alt={a.title} className="h-8 w-8 rounded" />
                <span className="truncate">{a.title}</span>
              </button>
            </li>
          ))}
          {found.data.items.length === 0 && <li className="text-xs text-mute">No artwork matches.</li>}
        </ul>
      )}
      <div className="flex items-center gap-2">
        <Button small disabled={!operator || act.busy} onClick={() => file.current?.click()}>
          Upload an image
        </Button>
        <input
          ref={file}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f && operator) act.run(async () => onSaved(await uploadReference(design.id, f, { actor: operator, role, strength })));
          }}
        />
        <span className="text-[11px] text-mute">Uploads have unknown rights: versions made with them need a rights review.</span>
      </div>
      {active > design.max_refs && <p className="text-[11px] text-warn">Only the first {design.max_refs} active references are sent with a pass.</p>}
      <ErrorBox error={act.error} />
    </div>
  );
}

function VersionList({
  design,
  selected,
  compare,
  onSelect,
  onCompare,
}: {
  design: Design;
  selected: string | null;
  compare: string | null;
  onSelect: (id: string) => void;
  onCompare: (id: string | null) => void;
}) {
  return (
    <ul className="space-y-1">
      {ordered(design.versions)
        // Walk the whole tree first so children of a discarded edit stay reachable.
        .filter(({ v }) => v.state !== "discarded")
        .map(({ v, depth }) => (
        <li key={v.id} style={{ paddingLeft: depth * 12 }}>
          <div
            className={cx(
              "flex items-center gap-2 rounded-md border p-1.5 text-xs transition",
              v.id === selected ? "border-gold bg-coal" : v.id === compare ? "border-gold/50" : "border-line hover:border-gold/60",
            )}
          >
            <button className="flex min-w-0 flex-1 items-center gap-2 text-left" onClick={() => onSelect(v.id)} title="Show this version">
              <Img id={v.thumbnail} alt={v.title} className="h-10 w-10 shrink-0 rounded" />
              <span className="min-w-0">
                <span className="block font-semibold">
                  v{v.number} <span className="font-normal text-mute">{v.label || v.action}</span>
                </span>
                <span className="flex flex-wrap gap-1">
                  {v.id === design.lead_version_id && <Badge tone="gold">lead</Badge>}
                  {v.state === "proposed" && <Badge tone="warn">proposed edit</Badge>}
                  {v.status === "quarantined" && <Badge tone="bad">held</Badge>}
                  {v.checks.palette && (
                    <Badge tone={v.checks.palette.passes ? "ok" : "warn"}>
                      palette {Math.round((v.checks.palette.share_in_palette ?? 0) * 100)}%
                    </Badge>
                  )}
                </span>
              </span>
            </button>
            <button
              className={cx("rounded px-1.5 py-0.5 text-[11px]", v.id === compare ? "text-gold" : "text-mute hover:text-gold")}
              onClick={() => onCompare(v.id === compare ? null : v.id)}
              title="Compare side by side with the selected version"
              disabled={v.id === selected}
            >
              {v.id === compare ? "comparing" : "compare"}
            </button>
          </div>
        </li>
      ))}
    </ul>
  );
}

// ---- center: preview, compare, details ----------------------------------------------------

function VersionFacts({ v, design }: { v: Version; design: Design }) {
  const parent = design.versions.find((p) => p.id === v.parent_version_id);
  const pc = v.checks.palette;
  return (
    <div className="space-y-2 text-xs text-mute">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold text-text">v{v.number}</span>
        <Badge>{v.action === "source" ? "original artwork" : pretty(v.action)}</Badge>
        {parent && <span>from v{parent.number}</span>}
        <span>
          by {v.created_by}, {when(v.created_at)}
        </span>
        <Badge tone={v.commercial_status === "blocked" ? "bad" : v.commercial_status === "needs_rights_review" ? "warn" : "plain"}>
          {pretty(v.commercial_status)}
        </Badge>
        <Badge>{pretty(v.ip_basis)}</Badge>
        <Link href={`/artwork?id=${v.artwork_id}`} className="text-gold hover:underline">
          Open in Artwork Library
        </Link>
      </div>
      {pc && (
        <p>
          Palette {pc.palette.join(", ")}: {Math.round((pc.share_in_palette ?? 0) * 100)}% of the art is in it
          {v.checks.local_steps?.some((s) => s.op === "snap_to_palette") ? " (enforced locally)" : ""}
          {pc.off_palette.length > 0 && <> · off-palette: {pc.off_palette.map((o) => o.hex).join(", ")}</>}
        </p>
      )}
      {v.refs.length > 0 && <p>References used: {v.refs.map((r) => `${r.label} (${r.role} ${r.strength}%)`).join("; ")}</p>}
      {v.instruction && (
        <details>
          <summary className="cursor-pointer hover:text-gold">Instruction sent</summary>
          <pre className="mt-1 whitespace-pre-wrap rounded border border-line bg-ink p-2 text-[11px] leading-relaxed">{v.instruction}</pre>
        </details>
      )}
    </div>
  );
}

function Center({
  design,
  selected,
  compare,
  setCompare,
  onChanged,
}: {
  design: Design;
  selected: Version | null;
  compare: Version | null;
  setCompare: (id: string | null) => void;
  onChanged: (d: Design) => void;
}) {
  const { operator } = useOperator();
  const act = useAction();
  if (!selected) return <Empty>Select a version on the left.</Empty>;
  const lead = selected.id === design.lead_version_id;
  return (
    <div className="space-y-3">
      <Card
        title={compare ? `Comparing v${selected.number} and v${compare.number}` : `Version ${selected.number}`}
        right={
          <div className="flex flex-wrap gap-2">
            {compare && (
              <Button small tone="ghost" onClick={() => setCompare(null)}>
                End comparison
              </Button>
            )}
            <Button
              small
              tone={lead ? "plain" : "gold"}
              disabled={!operator || act.busy || lead || selected.status === "quarantined"}
              onClick={() => act.run(async () => onChanged(await send<Design>("POST", `/studio/designs/${design.id}/lead`, { actor: operator, version_id: selected.id })))}
            >
              {lead ? "Lead design" : "Make lead design"}
            </Button>
          </div>
        }
      >
        <ErrorBox error={act.error} />
        <div className={cx("grid gap-3", compare && "md:grid-cols-2")}>
          {[selected, ...(compare ? [compare] : [])].map((v) => (
            <figure key={v.id} className="space-y-2">
              <Img id={v.image} alt={v.title} className="max-h-[62vh] w-full rounded-md" />
              <figcaption>
                <VersionFacts v={v} design={design} />
              </figcaption>
            </figure>
          ))}
        </div>
      </Card>
      <Layouts design={design} onChanged={onChanged} />
    </div>
  );
}

function FitList({ layout }: { layout: Layout }) {
  return (
    <ul className="space-y-1 text-xs">
      {layout.checks.fit.map((f, i) => (
        <li key={i} className="flex gap-2">
          <Badge tone={f.level === "ok" ? "ok" : f.level === "problem" ? "bad" : "warn"}>{f.level}</Badge>
          <span className="text-mute">
            {f.machine && <span className="text-text">{f.machine}: </span>}
            {f.detail} {f.evidence && <span>({f.evidence})</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}

function Layouts({ design, onChanged }: { design: Design; onChanged: (d: Design) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const jobs = useJobs(5000);
  const running = jobs.data?.find((j) => j.state === "running");
  // When a mockup job this page started ends, load the design again so the mockup shows.
  const [myJob, setMyJob] = useState<string | null>(null);
  const ended = myJob ? jobs.data?.find((j) => j.id === myJob && j.state !== "running") : undefined;
  useEffect(() => {
    if (!ended) return;
    setMyJob(null);
    void get<Design>(`/studio/designs/${design.id}`).then(onChanged, () => undefined);
  }, [ended?.id]);
  if (design.layouts.length === 0) return null;
  return (
    <Card title="Product layouts" right={<span className="text-[11px] text-mute">Kept apart from the art; the art is never changed</span>}>
      <ErrorBox error={act.error} />
      <div className="grid gap-3 lg:grid-cols-2">
        {design.layouts.map((l) => {
          const prod = l.production.at(-1);
          const place = prod?.operations.find((o) => o.op === "place");
          return (
            <div key={l.id} className="rounded-md border border-line p-3">
              <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
                <span className="font-semibold">{pretty(l.product)}</span>
                <span className="text-mute">from v{l.version_number}</span>
                <Badge>{pretty(l.process)}</Badge>
                <Badge tone={l.status === "approved" ? "ok" : l.status === "rejected" ? "bad" : "plain"}>{l.status}</Badge>
              </div>
              {prod && (
                <a href={assetUrl(prod.asset_id)} target="_blank" rel="noreferrer" title="Open the production file">
                  <Img id={prod.asset_id} alt="production file" className="max-h-64 w-full rounded" />
                </a>
              )}
              <p className="mt-2 text-xs text-mute">
                Print area {l.print_area.width_in} x {l.print_area.height_in} in ({l.print_area.evidence})
                {place?.art_in && <> · art {place.art_in[0]} x {place.art_in[1]} in at {place.effective_dpi} dpi</>}
                {l.print_area.diameter_in ? <> · tumbler {l.print_area.diameter_in} in across</> : null}
              </p>
              <div className="mt-2">
                <FitList layout={l} />
              </div>
              {l.checks.equipment.length > 0 && (
                <p className="mt-2 text-xs text-mute">Machines: {l.checks.equipment.map((e) => `${e.name} (${e.ownership})`).join(", ")}</p>
              )}
              {l.checks.notes.map((n) => (
                <p key={n} className="text-[11px] text-mute">
                  {n}
                </p>
              ))}
              {l.mockups.length > 0 && (
                <div className="mt-2 grid grid-cols-2 gap-2">
                  {l.mockups.map((mk) => (
                    <Img key={mk.id} id={mk.asset_id} alt="mockup" className="w-full rounded" />
                  ))}
                </div>
              )}
              <div className="mt-2 flex flex-wrap gap-2">
                <Button
                  small
                  disabled={!operator || act.busy || Boolean(running)}
                  title={running ? "One step runs at a time" : "One image call; stored apart from the art"}
                  onClick={() =>
                    act.run(async () => {
                      const r = await send<{ job: Job }>("POST", `/studio/layouts/${l.id}/mockup`, { actor: operator });
                      if (r.job) setMyJob(r.job.id);
                      void jobs.reload();
                      return r;
                    })
                  }
                >
                  Make a mockup
                </Button>
                {(["approved", "rejected", "draft"] as const)
                  .filter((s) => s !== l.status)
                  .map((s) => (
                    <Button
                      key={s}
                      small
                      tone={s === "rejected" ? "danger" : "plain"}
                      disabled={!operator || act.busy}
                      onClick={() => act.run(async () => onChanged(await send<Design>("POST", `/studio/layouts/${l.id}/status`, { actor: operator, status: s })))}
                    >
                      {s === "approved" ? "Approve layout" : s === "rejected" ? "Reject" : "Back to draft"}
                    </Button>
                  ))}
              </div>
              <p className="mt-1 text-[11px] text-mute">Not verified on a machine. Sizes marked estimate or sourced still need a check on the real blank.</p>
            </div>
          );
        })}
      </div>
    </Card>
  );
}

// ---- right: controls ------------------------------------------------------------------------

function Field({ name, value, onChange, rows = 1, placeholder }: { name: string; value: string; onChange: (v: string) => void; rows?: number; placeholder?: string }) {
  return (
    <label className="block">
      <span className="text-[11px] text-mute">{name}</span>
      {rows > 1 ? (
        <textarea value={value} onChange={(e) => onChange(e.target.value)} rows={rows} maxLength={600} placeholder={placeholder} className={cx(input, "w-full")} />
      ) : (
        <input value={value} onChange={(e) => onChange(e.target.value)} maxLength={600} placeholder={placeholder} className={cx(input, "w-full")} />
      )}
    </label>
  );
}

function PaletteChips({ c, set }: { c: Controls; set: (p: Partial<Controls>) => void }) {
  const [pick, setPick] = useState("#000000");
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-1">
        {c.palette_hex.map((h) => (
          <button
            key={h}
            className="flex items-center gap-1 rounded border border-line px-1.5 py-0.5 text-[11px] hover:border-bad"
            title="Remove this colour"
            onClick={() => set({ palette_hex: c.palette_hex.filter((x) => x !== h) })}
          >
            <span className="inline-block h-3 w-3 rounded-sm border border-line" style={{ background: h }} />
            {h} ×
          </button>
        ))}
        <input type="color" value={pick} onChange={(e) => setPick(e.target.value)} className="h-6 w-8 rounded border border-line bg-ink" aria-label="Pick a palette colour" />
        <Button small tone="ghost" disabled={c.palette_hex.length >= 8 || c.palette_hex.includes(pick)} onClick={() => set({ palette_hex: [...c.palette_hex, pick] })}>
          Add colour
        </Button>
      </div>
      <label className="flex items-center gap-2 text-[11px] text-mute">
        <input type="checkbox" checked={c.enforce_palette} disabled={c.palette_hex.length === 0} onChange={(e) => set({ enforce_palette: e.target.checked })} />
        Enforce exactly (snap every pixel to these colours after the image comes back)
      </label>
    </div>
  );
}

function CapabilityTable({ caps }: { caps: Record<string, { label: string; how: How; note: string }> }) {
  return (
    <table className="w-full text-[11px]">
      <tbody>
        {Object.entries(caps).map(([k, c]) => (
          <tr key={k} className="border-t border-line/50 align-top">
            <td className="py-1 pr-2">{c.label}</td>
            <td className="py-1 pr-2">
              <Badge tone={howTone(c.how)}>{HOW_LABEL[c.how]}</Badge>
            </td>
            <td className="py-1 text-mute">{c.note}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function PassControls({
  design,
  caps,
  action,
  base,
  onDone,
}: {
  design: Design;
  caps: StudioCapabilities;
  action: Action;
  base: Version | null;
  onDone: () => void;
}) {
  const { operator } = useOperator();
  const act = useAction();
  const [c, setC] = useState<Controls>(EMPTY_CONTROLS);
  // Restyle (Visual Style Studio): redraw the starting version in new styles, keeping the
  // subject, composition, proportions and placement. The original stays as its own version.
  const [restyle, setRestyle] = useState<Blend>(EMPTY_BLEND);
  const lib = useData(() => loadLibrary(), []);
  const [count, setCount] = useState(3);
  const [backend, setBackend] = useState(caps.backends[0]?.key ?? "codex_cli");
  const [brief, setBrief] = useState(design.brief);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [myJob, setMyJob] = useState<string | null>(null);
  const jobs = useJobs(3000);
  const running = jobs.data?.find((j) => j.state === "running");
  const ended = myJob ? jobs.data?.find((j) => j.id === myJob && j.state !== "running") : undefined;
  const reported = useRef<string | null>(null);
  useEffect(() => {
    if (ended && reported.current !== ended.id) {
      reported.current = ended.id;
      onDone();
    }
  }, [ended?.id]);
  useEffect(() => setBrief(design.brief), [design.brief]);
  const set = (p: Partial<Controls>) => {
    setC((old) => ({ ...old, ...p }));
    setPreview(null);
  };
  const baseId = action === "generate" ? null : base?.id ?? null;
  // The preview is tied to what it previewed; any change clears it.
  useEffect(() => setPreview(null), [action, baseId, count, backend, design.references.map((r) => `${r.id}${r.role}${r.strength}${r.active}`).join()]);
  const restyling = action !== "generate" && !isEmpty(restyle);
  useEffect(() => setPreview(null), [JSON.stringify(restyle)]);
  const spec = () => {
    // A variant applies to a starting version only.
    const base = action === "generate" ? { ...c, variant: "" } : c;
    return { action, base_version_id: baseId, controls: restyling ? { ...base, restyle } : base, count: action === "variation" ? count : 1, backend };
  };
  const caps0 = caps.backends.find((b) => b.key === backend);

  const doPreview = () =>
    act.run(async () => {
      if (action === "generate" && brief !== design.brief) await send("PUT", `/studio/designs/${design.id}`, { actor: operator, brief });
      setPreview(await send<Preview>("POST", `/studio/designs/${design.id}/preview`, spec()));
      setMessage(null);
    });
  const doRun = () =>
    act.run(async () => {
      const r = await send<{ pass_id: string; job: Job | null; message: string }>("POST", `/studio/designs/${design.id}/passes`, { actor: operator, ...spec() });
      setMessage(r.message);
      if (r.job) setMyJob(r.job.id);
      void jobs.reload();
      onDone();
    });

  return (
    <div className="space-y-3">
      {action !== "generate" && (
        <div className="flex items-center gap-2 rounded-md border border-line p-2 text-xs">
          {base ? (
            <>
              <Img id={base.thumbnail} alt={base.title} className="h-10 w-10 rounded" />
              <span>
                Starting from <strong>v{base.number}</strong>
                <span className="block text-mute">Select another version on the left to branch from it.</span>
              </span>
            </>
          ) : (
            <span className="text-mute">Select the version to start from.</span>
          )}
        </div>
      )}
      {action === "generate" && <Field name="Brief" value={brief} onChange={(v) => { setBrief(v); setPreview(null); }} rows={3} placeholder="What should this design be?" />}
      <div className="space-y-2">
        <Field name="Keep" value={c.keep} onChange={(v) => set({ keep: v })} rows={2} placeholder="e.g. the bowed barbell and the chalk cloud" />
        <Field name="Change" value={c.change} onChange={(v) => set({ change: v })} rows={2} placeholder="e.g. the typography: heavier, condensed" />
        <Field name="Avoid" value={c.avoid} onChange={(v) => set({ avoid: v })} rows={2} placeholder="e.g. gradients, drop shadows" />
      </div>
      {action !== "generate" && (caps.variants ?? []).length > 0 && (
        <div className="space-y-2 rounded-md border border-line p-2" data-testid="variants">
          <div className={label}>Design variant</div>
          <p className="text-[11px] text-mute">The same design in the same visual language, changed in one way. Each variant is a new version; this one stays.</p>
          <div className="flex flex-wrap gap-1.5">
            {(caps.variants ?? []).map((v) => (
              <button
                key={v.key}
                type="button"
                data-testid={`variant-${v.key}`}
                title={`Changes ${v.changes}. Keeps ${v.keeps}.`}
                className={cx("rounded-full border px-2 py-0.5 text-[11px]", c.variant === v.key ? "border-gold bg-gold/10 text-gold-hi" : "border-line text-mute hover:border-gold/60")}
                onClick={() => set({ variant: c.variant === v.key ? "" : v.key })}
              >
                {v.label}
              </button>
            ))}
          </div>
        </div>
      )}
      {action !== "generate" && (
        <div className="space-y-2 rounded-md border border-line p-2" data-testid="restyle">
          <div className={label}>Restyle</div>
          <p className="text-[11px] text-mute">Redraw this version in another style. The subject, composition and placement stay; the original stays as its own version. For one part only, use Edit an area.</p>
          <div className="flex flex-wrap gap-1.5">
            {(lib.data?.quick_transforms ?? []).map((q) => (
              <button
                key={q.key}
                type="button"
                data-testid={`quick-${q.key}`}
                className={cx("rounded-full border px-2 py-0.5 text-[11px]", JSON.stringify(asBlend(q.blend).picks) === JSON.stringify(restyle.picks) ? "border-gold bg-gold/10 text-gold-hi" : "border-line text-mute hover:border-gold/60")}
                onClick={() => setRestyle(asBlend(q.blend))}
              >
                {q.label}
              </button>
            ))}
          </div>
          <StyleStudio testId="restyle-styles" title="Or choose styles" value={restyle} onChange={setRestyle} context={{ artworkId: base?.artwork_id ?? null }} />
          {restyling && (
            <button type="button" className="text-[11px] text-mute hover:text-gold" onClick={() => setRestyle(EMPTY_BLEND)}>
              Don&apos;t restyle
            </button>
          )}
        </div>
      )}
      <details open className="rounded-md border border-line p-2">
        <summary className={cx(label, "cursor-pointer")}>Creative controls</summary>
        <div className="mt-2 space-y-2">
          <Field name="Subject" value={c.subject} onChange={(v) => set({ subject: v })} />
          <Field name="Composition" value={c.composition} onChange={(v) => set({ composition: v })} />
          <Field name="Palette" value={c.palette} onChange={(v) => set({ palette: v })} placeholder="e.g. black and bone white only" />
          <PaletteChips c={c} set={set} />
          <Field name="Typography" value={c.typography} onChange={(v) => set({ typography: v })} />
          <Field name="Texture" value={c.texture} onChange={(v) => set({ texture: v })} />
          <div className="grid grid-cols-2 gap-2">
            <label className="block text-[11px] text-mute">
              Aspect
              <select value={c.aspect} onChange={(e) => set({ aspect: e.target.value })} className={cx(input, "w-full")}>
                {caps.aspects.map((a) => (
                  <option key={a} value={a}>
                    {a === "keep" ? "same as start" : a}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-[11px] text-mute">
              Background
              <select value={c.background} onChange={(e) => set({ background: e.target.value })} className={cx(input, "w-full")}>
                {caps.backgrounds.map((a) => (
                  <option key={a} value={a}>
                    {a === "keep" ? "as the model makes it" : a}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>
      </details>
      <div className="flex flex-wrap items-end gap-2">
        {action === "variation" && (
          <label className="text-[11px] text-mute">
            Variations
            <select value={count} onChange={(e) => setCount(Number(e.target.value))} className={cx(input, "block")}>
              {[2, 3, 4].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="flex-1 text-[11px] text-mute">
          Image model
          <select value={backend} onChange={(e) => setBackend(e.target.value)} className={cx(input, "block w-full")}>
            {caps.backends.map((b) => (
              <option key={b.key} value={b.key}>
                {b.label}: {b.model}
              </option>
            ))}
          </select>
        </label>
      </div>
      {caps0 && (
        <details className="rounded-md border border-line p-2">
          <summary className="cursor-pointer text-[11px] text-mute hover:text-gold">What this model takes directly, and what goes into the prompt</summary>
          <div className="mt-2">
            <CapabilityTable caps={caps0.controls} />
          </div>
        </details>
      )}
      <ErrorBox error={act.error} />
      {running && running.id !== myJob ? (
        <div className="rounded-md border border-line p-2">
          <RunningJob job={running} onChanged={() => void jobs.reload()} />
          <p className="mt-1 text-[11px] text-mute">One step runs at a time; generating comes back when it ends.</p>
        </div>
      ) : running ? (
        <div className="rounded-md border border-line p-2">
          <RunningJob job={running} onChanged={() => void jobs.reload()} />
        </div>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button disabled={!operator || act.busy || (action !== "generate" && !base)} onClick={doPreview}>
          Preview instructions
        </Button>
        <Button tone="gold" disabled={!operator || act.busy || !preview || Boolean(running)} onClick={doRun} title={preview ? "" : "Preview the instructions first"}>
          {action === "variation" ? `Create ${count} variations` : action === "refine" ? "Refine" : "Generate"}
        </Button>
      </div>
      {message && <p className="text-xs text-mute">{message}</p>}
      {ended && (
        <p className={ended.state === "finished" ? "text-xs text-ok" : "text-xs text-bad"}>
          {ended.state === "finished" ? "Done" : ended.state}: {ended.log_tail.at(-1) ?? ""}
        </p>
      )}
      {preview && (
        <div className="space-y-2 rounded-md border border-gold/40 p-2">
          <div className={label}>Instructions to be sent ({preview.prompts.length})</div>
          {preview.prompts.map((p, i) => (
            <pre key={i} className="max-h-64 overflow-auto whitespace-pre-wrap rounded border border-line bg-ink p-2 text-[11px] leading-relaxed">
              {preview.prompts.length > 1 && <strong className="text-gold">Output {i + 1}{"\n"}</strong>}
              {p}
            </pre>
          ))}
          <p className="text-[11px] text-mute">
            Images attached: {action === "generate" ? "" : "the starting version, then "}
            {preview.refs.length ? preview.refs.map((r) => `${r.label} (${r.role})`).join(", ") : "no references"}. {preview.note}
          </p>
        </div>
      )}
    </div>
  );
}

function ApplyToProduct({ design, caps, version, onDone }: { design: Design; caps: StudioCapabilities; version: Version | null; onDone: (d: Design) => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [product, setProduct] = useState<ProductKey>("tee_back");
  const opts = useData(() => get<ProductOptions>(`/studio/products/${product}`), [product]);
  const [process, setProcess] = useState<string>("");
  const [machines, setMachines] = useState<string[]>([]);
  const [w, setW] = useState("");
  const [h, setH] = useState("");
  const [dia, setDia] = useState("");
  const [scale, setScale] = useState(0.9);
  const [ox, setOx] = useState(0);
  const [oy, setOy] = useState(0.5);
  const [repeat, setRepeat] = useState(1);
  const p = opts.data;
  useEffect(() => {
    if (!p) return;
    const first = p.processes[0];
    setProcess(first?.process ?? "");
    setW("");
    setH("");
    setDia(p.product.default_diameter_in ? String(p.product.default_diameter_in) : "");
    setRepeat(1);
  }, [p?.product.key]);
  const chosen = p?.processes.find((x) => x.process === process);
  useEffect(() => {
    setMachines(chosen ? [...new Set(chosen.steps.flatMap((s) => s.machines.map((m) => m.id)))] : []);
  }, [chosen?.process, p?.product.key]);
  const widthShown = p ? (p.product.wrap && dia ? (Math.PI * Number(dia) - 0.25).toFixed(2) : String(p.product.width_in)) : "";
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 rounded-md border border-line p-2 text-xs">
        {version ? (
          <>
            <Img id={version.thumbnail} alt={version.title} className="h-10 w-10 rounded" />
            <span>
              Layout from <strong>v{version.number}</strong>
              {version.id === design.lead_version_id ? " (lead)" : ""}. The art itself is not changed.
            </span>
          </>
        ) : (
          <span className="text-mute">Select a version.</span>
        )}
      </div>
      <div className="grid grid-cols-3 gap-1">
        {caps.products.map((x) => (
          <button
            key={x.key}
            onClick={() => setProduct(x.key)}
            className={cx("rounded-md border p-2 text-left text-xs", product === x.key ? "border-gold text-gold" : "border-line hover:border-gold/60")}
          >
            <span className="block font-semibold">{x.name}</span>
            <span className="text-mute">{x.placement}</span>
          </button>
        ))}
      </div>
      <ErrorBox error={opts.error} />
      {!p ? (
        <Loading />
      ) : (
        <>
          <div className="rounded-md border border-line p-2 text-xs">
            <div className={label}>Dimensions and placement</div>
            <p className="mt-1 text-mute">
              Print area {widthShown} x {p.product.height_in} in, {p.product.placement} <Badge tone="warn">{p.product.area_evidence}</Badge>
            </p>
            <p className="text-[11px] text-mute">{p.product.area_note}</p>
            <div className="mt-2 grid grid-cols-3 gap-2">
              {p.product.wrap ? (
                <label className="text-[11px] text-mute">
                  Diameter in
                  <input value={dia} onChange={(e) => setDia(e.target.value)} className={cx(input, "w-full")} inputMode="decimal" />
                </label>
              ) : (
                <label className="text-[11px] text-mute">
                  Width in
                  <input value={w} onChange={(e) => setW(e.target.value)} placeholder={String(p.product.width_in)} className={cx(input, "w-full")} inputMode="decimal" />
                </label>
              )}
              <label className="text-[11px] text-mute">
                Height in
                <input value={h} onChange={(e) => setH(e.target.value)} placeholder={String(p.product.height_in)} className={cx(input, "w-full")} inputMode="decimal" />
              </label>
              {p.product.wrap && (
                <label className="text-[11px] text-mute">
                  Copies around
                  <select value={repeat} onChange={(e) => setRepeat(Number(e.target.value))} className={cx(input, "w-full")}>
                    {[1, 2, 3].map((n) => (
                      <option key={n}>{n}</option>
                    ))}
                  </select>
                </label>
              )}
            </div>
            <label className="mt-2 flex items-center gap-2 text-[11px] text-mute">
              Art width {Math.round(scale * 100)}%
              <input type="range" min={0.1} max={1} step={0.05} value={scale} onChange={(e) => setScale(Number(e.target.value))} className="flex-1" />
            </label>
            <div className="mt-1 grid grid-cols-2 gap-2">
              <label className="text-[11px] text-mute">
                Move right (in)
                <input type="number" step={0.25} value={ox} onChange={(e) => setOx(Number(e.target.value))} className={cx(input, "w-full")} />
              </label>
              <label className="text-[11px] text-mute">
                From the top (in)
                <input type="number" step={0.25} min={0} value={oy} onChange={(e) => setOy(Number(e.target.value))} className={cx(input, "w-full")} />
              </label>
            </div>
          </div>
          <div className="space-y-2">
            <div className={label}>Process and equipment</div>
            {p.holdings === 0 && <p className="text-xs text-warn">My Equipment is empty, so no machine can be matched. Add your planned machines on the Equipment page.</p>}
            {p.processes.map((o) => (
              <label key={o.process} className={cx("block rounded-md border p-2 text-xs", process === o.process ? "border-gold" : "border-line")}>
                <span className="flex items-center gap-2">
                  <input type="radio" name="process" checked={process === o.process} onChange={() => setProcess(o.process)} />
                  <span className="font-semibold">{o.name}</span>
                  {o.covered ? <Badge tone="ok">covered</Badge> : <Badge tone="warn">{o.missing.length} step(s) without a machine</Badge>}
                  {o.capability_classes.map((c) => (
                    <Badge key={c} tone={c === "current" ? "ok" : "gold"}>
                      {pretty(c)}
                    </Badge>
                  ))}
                </span>
                <ol className="mt-1 list-decimal space-y-0.5 pl-6 text-mute">
                  {o.steps.map((s) => (
                    <li key={s.does}>
                      {s.does}:{" "}
                      {s.machines.length ? (
                        s.machines.map((m) => (
                          <span key={m.id} className="text-text">
                            {m.name} <span className="text-mute">({pretty(m.capability_class)})</span>{" "}
                          </span>
                        ))
                      ) : (
                        <span className="text-warn">no machine in My Equipment</span>
                      )}
                    </li>
                  ))}
                </ol>
                {o.notes.map((n) => (
                  <p key={n} className="mt-1 text-[11px] text-mute">
                    {n}
                  </p>
                ))}
              </label>
            ))}
          </div>
          {chosen && machines.length > 0 && (
            <div className="space-y-1 text-xs">
              <div className={label}>Machine specifications</div>
              {machines.map((id) => {
                const m = p.machines[id];
                if (!m) return null;
                return (
                  <details key={id} className="rounded border border-line p-2">
                    <summary className="cursor-pointer">
                      {m.name} <Badge tone="gold">{pretty(m.ownership)}</Badge>
                    </summary>
                    <ul className="mt-1 space-y-0.5 text-[11px] text-mute">
                      {Object.entries(m.specs).map(([k, s]) => (
                        <li key={k}>
                          {pretty(k)}: <span className="text-text">{Array.isArray(s.value) ? s.value.join(", ") : String(s.value ?? "unknown")}</span> ({s.evidence})
                          {s.note ? ` · ${s.note}` : ""}
                        </li>
                      ))}
                    </ul>
                  </details>
                );
              })}
            </div>
          )}
          <ErrorBox error={act.error} />
          <Button
            tone="gold"
            disabled={!operator || act.busy || !version || !process}
            onClick={() =>
              act.run(async () => {
                if (!version) return;
                const body = {
                  actor: operator,
                  version_id: version.id,
                  product,
                  process,
                  equipment_model_ids: machines,
                  width_in: !p.product.wrap && w ? Number(w) : undefined,
                  height_in: h ? Number(h) : undefined,
                  diameter_in: p.product.wrap && dia ? Number(dia) : undefined,
                  scale,
                  offset_x_in: ox,
                  offset_y_in: oy,
                  repeat,
                };
                onDone(await send<Design>("POST", `/studio/designs/${design.id}/layouts`, body));
              })
            }
          >
            Create {p.product.name.toLowerCase()} layout
          </Button>
          <p className="text-[11px] text-mute">Made locally (no image call): a 300 dpi transparent print file, saved apart from the art with its size checks.</p>
        </>
      )}
    </div>
  );
}

// ---- the workspace --------------------------------------------------------------------------

type Step = "choose" | "edit" | "place" | "save";
const STEPS: [Step, string][] = [
  ["choose", "Choose artwork"],
  ["edit", "Edit artwork"],
  ["place", "Place on product"],
  ["save", "Save"],
];

function Stepper({ step, onStep }: { step: Step; onStep: (s: Step) => void }) {
  const at = STEPS.findIndex(([k]) => k === step);
  return (
    <ol className="mb-4 flex flex-wrap items-center gap-1 text-sm" aria-label="Steps">
      {STEPS.map(([k, name], i) => (
        <li key={k} className="flex items-center gap-1">
          <button
            onClick={() => onStep(k)}
            aria-current={k === step ? "step" : undefined}
            className={cx(
              "rounded-full border px-3 py-1.5 font-semibold transition",
              k === step ? "border-gold bg-gold text-ink" : i < at ? "border-gold/60 text-gold" : "border-line text-mute hover:border-gold/60",
            )}
          >
            {i + 1}. {name}
          </button>
          {i < STEPS.length - 1 && <span className="text-mute">→</span>}
        </li>
      ))}
    </ol>
  );
}

function ChooseStep({
  design,
  version,
  onSelect,
  onChanged,
  onEdit,
  onPlace,
}: {
  design: Design;
  version: Version;
  onSelect: (id: string) => void;
  onChanged: (d: Design) => void;
  onEdit: () => void;
  onPlace: () => void;
}) {
  const { operator } = useOperator();
  const act = useAction();
  const accepted = design.versions.filter((v) => v.state === "accepted");
  const lead = version.id === design.lead_version_id;
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
      <Card title={`Version ${version.number}${lead ? " · lead design" : ""}`}>
        <Img id={version.image} alt={version.title} className="max-h-[62vh] w-full rounded-md" />
        <div className="mt-3">
          <VersionFacts v={version} design={design} />
        </div>
      </Card>
      <div className="space-y-3">
        <Card title="Which version?">
          <div className="grid grid-cols-3 gap-2">
            {accepted.map((v) => (
              <button
                key={v.id}
                onClick={() => onSelect(v.id)}
                className={cx("rounded-md border p-1 text-left text-[11px]", v.id === version.id ? "border-gold bg-coal" : "border-line hover:border-gold/60")}
                title={v.label || v.action}
              >
                <Img id={v.thumbnail} alt={v.title} className="aspect-square w-full rounded" />
                <span className="mt-1 flex items-center gap-1">
                  v{v.number}
                  {v.id === design.lead_version_id && <Badge tone="gold">lead</Badge>}
                </span>
              </button>
            ))}
          </div>
          {design.source && (
            <p className="mt-2 text-[11px] text-mute">
              v1 is the original artwork. It is kept as its own reusable asset and never changed.
            </p>
          )}
          <ErrorBox error={act.error} />
          {!lead && (
            <Button
              small
              tone="ghost"
              disabled={!operator || act.busy || version.status === "quarantined"}
              onClick={() => act.run(async () => onChanged(await send<Design>("POST", `/studio/designs/${design.id}/lead`, { actor: operator, version_id: version.id })))}
            >
              Make v{version.number} the lead design
            </Button>
          )}
        </Card>
        <Button tone="gold" disabled={version.status === "quarantined"} onClick={onEdit}>
          Next: edit this artwork →
        </Button>
        <div>
          <Button tone="ghost" disabled={version.status === "quarantined"} onClick={onPlace}>
            Place it on a product as it is
          </Button>
        </div>
      </div>
    </div>
  );
}

function SavedLayouts({
  design,
  products,
  justSaved,
  onReopen,
  onNew,
}: {
  design: Design;
  products: StudioCapabilities["products"];
  justSaved: string | null;
  onReopen: (a: Arrangement) => void;
  onNew: () => void;
}) {
  const name = (k: string) => {
    const p = products.find((x) => x.key === k);
    return p ? `${p.name} ${p.placement}` : k;
  };
  return (
    <div className="space-y-3">
      <Card title="Saved layouts" right={<Button tone="gold" onClick={onNew}>Place on another product</Button>}>
        {design.arrangements.length === 0 ? (
          <p className="text-sm text-mute">No layouts saved yet. Place the artwork on a product and save it.</p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {design.arrangements.map((a) => (
              <div key={a.id} className={cx("rounded-md border p-2", a.id === justSaved ? "border-gold" : "border-line")} data-testid="saved-layout">
                {a.mockup_asset_id && <img src={assetUrl(a.mockup_asset_id)} alt={`${a.name} on the product`} className="w-full rounded" />}
                <p className="mt-2 text-sm font-semibold">{a.name}</p>
                <p className="text-[11px] text-mute">
                  {name(a.product)} · {a.layers.length} layers · saved by {a.updated_by}, {when(a.updated_at)}
                  {a.id === justSaved && " · just saved"}
                </p>
                {a.warnings.length > 0 && <p className="mt-1 text-[11px] text-warn">{a.warnings.join(" ")}</p>}
                <div className="mt-2 flex flex-wrap gap-2">
                  <Button small onClick={() => onReopen(a)}>
                    Reopen
                  </Button>
                  {a.production_asset_id && (
                    <a className="self-center text-xs text-gold hover:underline" href={assetUrl(a.production_asset_id)} target="_blank" rel="noreferrer">
                      Print file (300 dpi)
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
        {design.source && (
          <p className="mt-3 text-xs text-mute">
            The original artwork is unchanged and still in the{" "}
            <Link href={`/artwork?id=${design.source.id}`} className="text-gold hover:underline">
              Artwork Library
            </Link>
            .
          </p>
        )}
      </Card>
    </div>
  );
}

export function DesignWorkspace({ id, initialStep, initialLayout, initialLayered }: { id: string; initialStep?: string | null; initialLayout?: string | null; initialLayered?: string | null }) {
  const d = useData(() => get<Design>(`/studio/designs/${id}`), [id], 0);
  const caps = useData(() => get<StudioCapabilities>("/studio/capabilities"), []);
  const { operator } = useOperator();
  const act = useAction();
  const [selected, setSelected] = useState<string | null>(null);
  const [compare, setCompare] = useState<string | null>(null);
  const [tool, setTool] = useState<Action | "product">("refine");
  // Links can open a step directly ("Edit artwork", "Place on product", a saved layout).
  const [step, setStep] = useState<Step>(initialLayout ? "place" : initialLayered || initialStep === "layers" || initialStep === "area" ? "edit" : STEPS.some(([k]) => k === initialStep) ? (initialStep as Step) : "choose");
  const [placeOpened, setPlaceOpened] = useState(false);
  const [placeDirty, setPlaceDirty] = useState(false);
  const [savedN, setSavedN] = useState(0); // a fresh editor after each save: new baseline
  useEffect(() => {
    if (step === "place") setPlaceOpened(true);
    // An edit started earlier may have finished while another step was showing.
    if (step === "edit") void d.reload();
  }, [step]);
  const [arrangement, setArrangement] = useState<string | null>(initialLayout ?? null);
  const [editMode, setEditMode] = useState<"layers" | "area">(initialLayered || initialStep === "layers" ? "layers" : initialStep === "area" ? "area" : "layers");
  const [layeredDoc, setLayeredDoc] = useState<string | null>(initialLayered ?? null);
  const [justSaved, setJustSaved] = useState<string | null>(null);
  const design = d.data?.id === id ? d.data : null;
  const passRunning = design?.passes.some((p) => p.status === "running");
  // Keep the page fresh while a pass runs (its versions appear as they are made).
  useEffect(() => {
    if (!passRunning) return;
    const t = setInterval(() => void d.reload(), 4000);
    return () => clearInterval(t);
  }, [passRunning]);
  useEffect(() => {
    if (design && (!selected || !design.versions.some((v) => v.id === selected && v.state !== "discarded"))) {
      // Opened on a saved layered document: work on the version it last saved.
      const opened = initialLayered ? design.layered?.find((l) => l.id === initialLayered) : undefined;
      const start = opened && design.versions.some((v) => v.id === opened.version_id && v.state === "accepted") ? opened.version_id : null;
      setSelected(start ?? design.lead_version_id ?? design.versions.filter((v) => v.state === "accepted").at(-1)?.id ?? null);
    }
  }, [design?.id, design?.versions.length, design?.lead_version_id]);
  const byId = useMemo(() => new Map(design?.versions.map((v) => [v.id, v]) ?? []), [design]);
  if (!design || !caps.data) return d.error || caps.error ? <ErrorBox error={d.error ?? caps.error} /> : <Loading />;
  const sel = selected ? byId.get(selected) ?? null : null;
  // The guided steps work on accepted versions; a proposed edit is shown inside Edit.
  const work = sel && sel.state === "accepted" ? sel : byId.get(design.lead_version_id ?? "") ?? design.versions.find((v) => v.state === "accepted") ?? null;
  const cmp = compare && compare !== selected ? byId.get(compare) ?? null : null;
  const lastFailed = design.passes.find((p) => p.status === "failed" || p.status === "partial");
  const existing = design.arrangements.find((a) => a.id === arrangement) ?? null;
  const onChanged = (next: Design) => {
    // A just-accepted edit becomes the version to keep working on.
    const fresh = next.versions.find((v) => v.state === "accepted" && byId.get(v.id)?.state === "proposed");
    d.setData(next);
    if (fresh) setSelected(fresh.id);
  };
  const advanced = (
      <div className="grid gap-4 xl:grid-cols-[290px_minmax(0,1fr)_380px]">
        {/* Left: project artwork, references, versions */}
        <div className="space-y-3">
          {design.source && (
            <Card title="Original artwork">
              <Img id={design.source.image} alt={design.source.title} className="w-full rounded" />
              <p className="mt-2 text-xs text-mute">
                Kept as its own reusable asset: never edited by the Studio.{" "}
                <Link href={`/artwork?id=${design.source.id}`} className="text-gold hover:underline">
                  Library
                </Link>
              </p>
            </Card>
          )}
          <Card title="References">
            <ul className="space-y-2">
              {design.references.map((r) => (
                <ReferenceRow key={r.id} r={r} roles={caps.data!.roles} onSaved={d.setData} />
              ))}
            </ul>
            {design.references.length === 0 && <p className="mb-2 text-xs text-mute">No references yet. Each gets a role and a strength.</p>}
            <div className="mt-2">
              <AddReference design={design} roles={caps.data.roles} onSaved={d.setData} />
            </div>
          </Card>
          <Card title="Versions" right={<span className="text-[11px] text-mute">click to view · compare to pair</span>}>
            <VersionList design={design} selected={selected} compare={cmp?.id ?? null} onSelect={(v) => setSelected(v)} onCompare={setCompare} />
          </Card>
        </div>
        {/* Center: large preview, comparison, layouts */}
        <Center design={design} selected={sel} compare={cmp} setCompare={setCompare} onChanged={d.setData} />
        {/* Right: creative controls */}
        <div className="space-y-3">
          <Card title="Direct the next pass">
            <div className="mb-3 grid grid-cols-2 gap-1">
              {(["generate", "refine", "variation", "product"] as const).map((a) => (
                <button
                  key={a}
                  onClick={() => setTool(a)}
                  className={cx("rounded-md border px-2 py-2 text-xs font-semibold", tool === a ? "border-gold bg-coal text-gold" : "border-line hover:border-gold/60")}
                >
                  {ACTION_LABEL[a]}
                </button>
              ))}
            </div>
            {design.status !== "active" ? (
              <p className="text-xs text-mute">This design is archived. Reopen it to work on it.</p>
            ) : tool === "product" ? (
              <ApplyToProduct design={design} caps={caps.data} version={sel} onDone={d.setData} />
            ) : (
              <PassControls design={design} caps={caps.data} action={tool} base={sel} onDone={() => void d.reload()} />
            )}
          </Card>
          {design.passes.length > 0 && (
            <Card title="Passes">
              <ul className="space-y-1 text-xs">
                {design.passes.slice(0, 8).map((p) => (
                  <li key={p.id} className="flex flex-wrap items-center gap-2">
                    <Badge tone={p.status === "done" ? "ok" : p.status === "failed" ? "bad" : p.status === "running" ? "gold" : "warn"}>{p.status}</Badge>
                    <span>
                      {ACTION_LABEL[p.action]}
                      {p.base_number ? ` from v${p.base_number}` : ""} · {p.outputs} output{p.outputs > 1 ? "s" : ""}
                    </span>
                    <span className="text-mute">
                      {p.created_by}, {when(p.created_at)}
                    </span>
                    {p.status === "ready" && <RunRecorded id={p.id} onDone={() => void d.reload()} />}
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>
      </div>
  );
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <Link href="/studio" className="text-sm text-mute hover:text-gold">
          ← All artwork being edited
        </Link>
        <h2 className="text-lg font-semibold">{design.title}</h2>
        <Badge>{pretty(design.mode)}</Badge>
        <span className="text-xs text-mute">
          {plural(design.versions.filter((v) => v.state === "accepted").length, "version")} · {plural(design.arrangements.length, "saved layout")}
        </span>
        <Button
          small
          tone="ghost"
          disabled={!operator || act.busy}
          onClick={() =>
            act.run(async () => d.setData(await send<Design>("PUT", `/studio/designs/${design.id}`, { actor: operator, status: design.status === "active" ? "archived" : "active" })))
          }
        >
          {design.status === "active" ? "Archive design" : "Reopen design"}
        </Button>
        {(work?.artwork_id ?? design.source?.id) && <AddToProject kind="artwork" id={(work?.artwork_id ?? design.source?.id) as string} title={work?.title ?? design.title} />}
      </div>
      <ErrorBox error={act.error} />
      {lastFailed && lastFailed.problems.length > 0 && (
        <p className="mb-2 text-xs text-warn">
          Last {pretty(lastFailed.action)} pass ({lastFailed.status}): {lastFailed.problems.join("; ")}
        </p>
      )}
      <Stepper step={step} onStep={setStep} />
      {design.status !== "active" ? (
        <Empty>This design is archived. Reopen it to work on it.</Empty>
      ) : !work ? (
        <Empty>No version to work on yet. Use the advanced tools below to generate one.</Empty>
      ) : step === "choose" ? (
        <ChooseStep design={design} version={work} onSelect={setSelected} onChanged={onChanged} onEdit={() => setStep("edit")} onPlace={() => setStep("place")} />
      ) : step === "edit" ? (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-1 text-sm" role="tablist" aria-label="How to edit">
            {(
              [
                ["layers", "Edit layers: move, stretch, cut out, add text"],
                ["area", "Change an area with AI"],
              ] as const
            ).map(([k, label]) => (
              <button
                key={k}
                role="tab"
                aria-selected={editMode === k}
                onClick={() => setEditMode(k)}
                className={cx("rounded-md border px-3 py-1.5", editMode === k ? "border-gold bg-coal text-gold" : "border-line text-mute hover:text-gold")}
              >
                {label}
              </button>
            ))}
          </div>
          {/* Kept mounted while the AI tab is open, so unsaved layer work is not lost. */}
          <div hidden={editMode !== "layers"}>
            <LayerEditor
              design={design}
              version={work}
              docId={layeredDoc}
              onOpen={(docId) => {
                setLayeredDoc(docId);
                // The AI tab and the later steps then work on the reopened composition.
                const opened = design.layered?.find((l) => l.id === docId);
                if (opened && byId.get(opened.version_id)?.state === "accepted") setSelected(opened.version_id);
              }}
              onSaved={(next, vid, docId) => {
                d.setData(next);
                setSelected(vid);
                setLayeredDoc(docId);
              }}
              onPlace={() => {
                setArrangement(null);
                setStep("place");
              }}
            />
          </div>
          {editMode === "area" && (
            <AreaEditor
              design={design}
              version={work}
              onChanged={(next) => {
                // An accepted (or undone) AI change becomes the new starting point: the layer
                // editor opens it, not a layered document saved before it. Discarding a
                // proposal changes no accepted artwork, so the layer session stays as it is.
                const accepted = (x: Design) => x.versions.filter((v) => v.state === "accepted").map((v) => v.id).join();
                if (accepted(next) !== accepted(design)) setLayeredDoc(null);
                onChanged(next);
              }}
              reload={() => void d.reload()} onNext={() => { setArrangement(null); setStep("place"); }} />
          )}
        </>
      ) : step === "place" ? null : (
        <>
          {placeDirty && (
            <p className="mb-3 rounded-md border border-warn/60 p-2 text-sm text-warn" data-testid="unsaved-layout">
              Your layout on the product has changes that are not saved yet.{" "}
              <button className="font-semibold underline" onClick={() => setStep("place")}>
                Back to the product to save them
              </button>
            </p>
          )}
          <SavedLayouts
          design={design}
          products={caps.data.products}
          justSaved={justSaved}
          onReopen={(a) => {
            setArrangement(a.id);
            setStep("place");
          }}
          onNew={() => {
            setArrangement(null);
            setStep("place");
          }}
        />
        </>
      )}
      {/* Kept mounted after the first visit so a draft survives moving between steps. */}
      {placeOpened && work && design.status === "active" && (
        <div hidden={step !== "place"}>
          <Arranger
            key={`${existing?.id ?? "new"}-${work.id}-${savedN}`}
            design={design}
            products={caps.data.products}
            version={work}
            existing={existing}
            onDirty={setPlaceDirty}
            onSaved={(next, aid) => {
              d.setData(next);
              setSavedN((n) => n + 1);
              setJustSaved(aid);
              setArrangement(aid);
              setStep("save");
            }}
          />
        </div>
      )}
      <details className="mt-6 rounded-lg border border-line bg-panel/40 p-3" open={!work || undefined}>
        <summary className="cursor-pointer text-sm font-semibold text-mute hover:text-gold">
          Advanced: change the whole image, variations, references, print-ready layouts for planned equipment
        </summary>
        <div className="mt-3">{advanced}</div>
      </details>
    </div>
  );
}

function RunRecorded({ id, onDone }: { id: string; onDone: () => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [msg, setMsg] = useState<string | null>(null);
  // Follow the started job: the pass may still read "ready" on the first reload.
  const [myJob, setMyJob] = useState<string | null>(null);
  const jobs = useJobs(myJob ? 3000 : 60000);
  const ended = myJob ? jobs.data?.find((j) => j.id === myJob && j.state !== "running") : undefined;
  useEffect(() => {
    if (!ended) return;
    setMyJob(null);
    onDone();
  }, [ended?.id]);
  return (
    <>
      <Button
        small
        tone="ghost"
        disabled={!operator || act.busy}
        onClick={() =>
          act.run(async () => {
            const r = await send<{ message: string; job?: Job | null }>("POST", `/studio/passes/${id}/run`, { actor: operator });
            setMsg(r.message);
            if (r.job) setMyJob(r.job.id);
            onDone();
          })
        }
      >
        Run it
      </Button>
      {(msg || act.error) && <span className="text-mute">{act.error ?? msg}</span>}
    </>
  );
}

// ---- design list and new design -------------------------------------------------------------

export function DesignList({ onOpen, initialArtwork }: { onOpen: (id: string) => void; initialArtwork?: string | null }) {
  const list = useData(() => get<import("@/lib/studio").DesignSummary[]>("/studio/designs"), []);
  const { operator } = useOperator();
  const act = useAction();
  const [q, setQ] = useState("");
  const [brief, setBrief] = useState("");
  const [title, setTitle] = useState("");
  const found = useData(() => (q.trim().length >= 2 ? get<ArtworkPage>("/artwork", { q, limit: 12 }) : Promise.resolve(null)), [q]);
  const start = (body: Record<string, unknown>) =>
    act.run(async () => {
      const r = await send<{ id: string }>("POST", "/studio/designs", { actor: operator, ...body });
      onOpen(r.id);
    });
  const started = useRef(false);
  useEffect(() => {
    // Opened from an artwork ("Open in Studio"): reuse its design or start one.
    if (!initialArtwork || !list.data || !operator || started.current) return;
    started.current = true;
    const existing = list.data.find((x) => x.source_artwork_id === initialArtwork && x.status === "active");
    if (existing) onOpen(existing.id);
    else start({ source_artwork_id: initialArtwork });
  }, [initialArtwork, list.data, operator]);
  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
      <div>
        <ErrorBox error={list.error} />
        {list.data && list.data.length === 0 ? (
          <Empty>No designs yet. Start one from existing artwork or from a brief.</Empty>
        ) : (
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 2xl:grid-cols-4">
            {list.data?.map((x) => (
              <button key={x.id} onClick={() => onOpen(x.id)} className={cx("overflow-hidden rounded-md border text-left transition hover:border-gold/60", x.status === "archived" ? "border-line opacity-60" : "border-line")}>
                {x.lead_image ? <Img id={x.lead_image} alt={x.title} className="aspect-square w-full" /> : <div className="aspect-square w-full bg-coal" />}
                <div className="p-2 text-xs">
                  <div className="truncate font-semibold">{x.title}</div>
                  <div className="text-mute">
                    {x.versions} versions{x.lead_number ? ` · lead v${x.lead_number}` : ""} · {when(x.updated_at)}
                  </div>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
      <Card title="New design">
        <ErrorBox error={act.error} />
        <div className="space-y-2 text-sm">
          <div className={label}>From existing artwork</div>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search the Artwork Library…" className={cx(input, "w-full")} />
          <ul className="max-h-72 space-y-1 overflow-auto">
            {found.data?.items.map((a) => (
              <li key={a.id}>
                <button className="flex w-full items-center gap-2 rounded p-1 text-left text-xs hover:bg-coal disabled:opacity-40" disabled={!operator || act.busy} onClick={() => start({ source_artwork_id: a.id })}>
                  <Img id={a.thumbnail_asset_id ?? a.master_asset_id} alt={a.title} className="h-10 w-10 rounded" />
                  <span className="truncate">{a.title}</span>
                </button>
              </li>
            ))}
          </ul>
          <div className={cx(label, "pt-2")}>Or from a brief</div>
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title" maxLength={120} className={cx(input, "w-full")} />
          <textarea value={brief} onChange={(e) => setBrief(e.target.value)} rows={3} maxLength={4000} placeholder="What should it be?" className={cx(input, "w-full")} />
          <Button tone="gold" disabled={!operator || act.busy || !brief.trim() || !title.trim()} onClick={() => start({ title, brief })}>
            Start design
          </Button>
          <p className="text-[11px] text-mute">Then use Generate from brief on the right.</p>
        </div>
      </Card>
    </div>
  );
}

export function Hint({ children }: { children: ReactNode }) {
  return <p className="text-xs text-mute">{children}</p>;
}
