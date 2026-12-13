"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { assetUrl, get, send, type BrandSummary, type Job, type ProjectSummary } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, ErrorBox, cx, input, when } from "@/components/ui";
import { QUALITY_MODES } from "@/lib/quality";
import {
  VERDICT_TONE,
  confidenceWord,
  loadMeta,
  normalize,
  pct,
  setShare,
  type Analysed,
  type ArtworkDna,
  type Comparison,
  type Item,
  type Meta,
  type Observed,
  type Profile,
  type ProfileView,
  type Source,
} from "@/lib/dna";

const NOTE =
  "Shares are an estimate of how strongly each influence shows in the image, read from the picture by an AI analyst. They are not a measurement of how the image was made.";

export function useMeta() {
  return useData(() => loadMeta(), []);
}

/** One category as bars: label, share, confidence and the visible evidence. */
export function DnaBars({ items, limit = 6, testid }: { items: Item[]; limit?: number; testid?: string }) {
  if (!items?.length) return <p className="text-xs text-mute">Nothing read.</p>;
  return (
    <ul className="space-y-1" data-testid={testid}>
      {items.slice(0, limit).map((i) => (
        <li key={i.label} className="text-xs" title={[confidenceWord(i.confidence), i.evidence].filter(Boolean).join(" · ")}>
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-text">
              {i.label}
              {i.locked && <span className="ml-1 text-gold" title="Locked">🔒</span>}
            </span>
            <span className="tabular-nums text-mute">{pct(i.share)}</span>
          </div>
          <div className="mt-0.5 h-1.5 overflow-hidden rounded bg-ink">
            <div className={cx("h-full", (i.confidence ?? 0.5) >= 0.5 ? "bg-gold/80" : "bg-gold/40")} style={{ width: `${Math.max(2, i.share)}%` }} />
          </div>
          {i.evidence && <div className="mt-0.5 text-[11px] text-mute">Seen: {i.evidence}</div>}
        </li>
      ))}
    </ul>
  );
}

function Meter({ label, value, hint, evidence }: { label: string; value: number; hint?: string; evidence?: string }) {
  return (
    <div className="text-xs" title={hint}>
      <div className="flex justify-between">
        <span className="text-mute">{label}</span>
        <span className="tabular-nums">{Math.round(value)}</span>
      </div>
      <div className="mt-0.5 h-1.5 overflow-hidden rounded bg-ink">
        <div className="h-full bg-text/60" style={{ width: `${Math.max(2, value)}%` }} />
      </div>
      {evidence && <div className="mt-0.5 text-[11px] text-mute">{evidence}</div>}
    </div>
  );
}

/** A DNA profile, beginner categories first and everything else folded away. */
export function ProfileBody({ profile, meta, measured }: { profile: Profile; meta: Meta; measured?: Observed["measured"] | null }) {
  const beginner = meta.distributions.filter((d) => d.beginner && profile.distributions[d.key]?.length);
  const rest = meta.distributions.filter((d) => !d.beginner && profile.distributions[d.key]?.length);
  const ints = meta.intensities.filter((i) => profile.intensities[i.key]);
  return (
    <div className="space-y-3">
      {profile.summary && <p className="text-sm">{profile.summary}</p>}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {beginner.map((d) => (
          <div key={d.key}>
            <div className="mb-1 text-[11px] uppercase tracking-[0.12em] text-mute" title={d.hint}>
              {d.label}
            </div>
            <DnaBars items={profile.distributions[d.key] ?? []} limit={4} testid={`dna-${d.key}`} />
          </div>
        ))}
      </div>
      {ints.length > 0 && (
        <div>
          <div className="mb-1 text-[11px] uppercase tracking-[0.12em] text-mute">Intensities (each 0–100, independent)</div>
          <div className="grid grid-cols-2 gap-x-3 gap-y-1.5">
            {ints.slice(0, 4).map((i) => (
              <Meter key={i.key} label={i.label} hint={i.hint} value={profile.intensities[i.key]!.value} />
            ))}
          </div>
        </div>
      )}
      {(rest.length > 0 || ints.length > 4 || measured || profile.manufacturing || profile.guidelines || profile.excluded) && (
        <details className="text-xs" data-testid="dna-advanced">
          <summary className="cursor-pointer text-mute hover:text-gold">All characteristics</summary>
          <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
            {rest.map((d) => (
              <div key={d.key}>
                <div className="mb-1 text-[11px] uppercase tracking-[0.12em] text-mute" title={d.hint}>
                  {d.label}
                </div>
                <DnaBars items={profile.distributions[d.key] ?? []} />
              </div>
            ))}
          </div>
          {ints.length > 4 && (
            <div className="mt-3 grid grid-cols-2 gap-x-3 gap-y-1.5">
              {ints.slice(4).map((i) => (
                <Meter key={i.key} label={i.label} hint={i.hint} value={profile.intensities[i.key]!.value} evidence={profile.intensities[i.key]!.evidence} />
              ))}
            </div>
          )}
          {measured && Object.keys(measured).length > 0 && (
            <div className="mt-3">
              <div className="mb-1 text-[11px] uppercase tracking-[0.12em] text-mute">Measured from the pixels</div>
              <div className="grid grid-cols-2 gap-x-3">
                {meta.measured
                  .filter((m) => typeof measured[m.key] === "number")
                  .map((m) => (
                    <div key={m.key} className="flex justify-between" title={m.hint}>
                      <span className="text-mute">{m.label}</span>
                      <span className="tabular-nums">{Number(measured[m.key]).toFixed(1)}</span>
                    </div>
                  ))}
              </div>
              <p className="mt-1 text-[11px] text-mute">These are real measurements, unlike the estimated shares above.</p>
            </div>
          )}
          {profile.manufacturing?.methods?.length ? (
            <div className="mt-3">
              <div className="mb-1 text-[11px] uppercase tracking-[0.12em] text-mute">Manufacturing suitability (AI opinion)</div>
              {profile.manufacturing.methods.map((m) => (
                <div key={m.method}>
                  <Badge tone={m.verdict === "good" ? "ok" : m.verdict === "poor" ? "bad" : "plain"}>{m.verdict}</Badge> {m.method}
                  {m.why ? ` · ${m.why}` : ""}
                </div>
              ))}
            </div>
          ) : null}
          {profile.excluded && Object.keys(profile.excluded).length > 0 && (
            <p className="mt-3 text-mute">Never use: {Object.values(profile.excluded).flat().join(", ")}</p>
          )}
          {profile.guidelines && (
            <ul className="mt-3 text-mute">
              {Object.entries(profile.guidelines).map(([k, v]) => (
                <li key={k}>
                  {k}: {v}
                </li>
              ))}
            </ul>
          )}
        </details>
      )}
    </div>
  );
}

function BriefMatch({ m }: { m: NonNullable<Profile["brief_match"]> }) {
  if (!m.followed?.length && !m.deviated?.length && !m.unrequested?.length) return null;
  return (
    <div className="rounded-md border border-line p-2 text-xs" data-testid="dna-brief-match">
      <div className="text-text">Asked for vs what the image shows</div>
      {m.followed?.length ? <p className="mt-1 text-ok">Followed: {m.followed.join("; ")}</p> : null}
      {m.deviated?.length ? <p className="mt-1 text-warn">Different from the brief: {m.deviated.join("; ")}</p> : null}
      {m.unrequested?.length ? <p className="mt-1 text-mute">Not asked for: {m.unrequested.join("; ")}</p> : null}
    </div>
  );
}

/** Requested DNA vs DNA read from a result image, in words. */
export function ComparisonView({ c }: { c: Comparison }) {
  return (
    <div className="text-xs" data-testid="dna-comparison">
      <div className="text-mute">
        {c.followed} kept as asked · {c.deviated} drifted · similarity {Math.round(c.similarity * 100)}%
      </div>
      <ul className="mt-1 space-y-0.5">
        {c.rows.slice(0, 10).map((r, n) => (
          <li key={n} className="flex flex-wrap items-center gap-2">
            <Badge tone={VERDICT_TONE[r.verdict] ?? "plain"}>{r.verdict}</Badge>
            <span>{r.label}</span>
            <span className="text-mute">
              asked {r.intensity ? r.requested ?? "–" : pct(r.requested)} · seen {r.intensity ? r.observed ?? "–" : pct(r.observed)}
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-1 text-[11px] text-mute">{c.note}</p>
    </div>
  );
}

/** The Artwork DNA panel on an artwork's page. */
export function DnaPanel({ artworkId, quarantined }: { artworkId: string; quarantined?: boolean }) {
  const { operator } = useOperator();
  const meta = useMeta();
  const [pending, setPending] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const d = useData(() => get<ArtworkDna>(`/dna/artwork/${artworkId}`), [artworkId, pending], pending ? 6000 : 0);
  const reloadDna = d.reload;
  // Also stop waiting when the analysis job ends without a new reading (failed, cancelled,
  // unusable answer), so the buttons come back for a retry.
  useEffect(() => {
    if (!jobId) return;
    let stop = false;
    const t = setInterval(async () => {
      try {
        const job = (await get<Job[]>("/jobs")).find((j) => j.id === jobId);
        if (stop || (job && job.state === "running")) return;
      } catch {
        if (stop) return;
      }
      setJobId(null);
      setPending(null);
      void reloadDna();
    }, 6000);
    return () => {
      stop = true;
      clearInterval(t);
    };
  }, [jobId, reloadDna]);
  const act = useAction();
  const [mode, setMode] = useState<"view" | "edit" | "generate" | "style" | "apply">("view");
  const v = d.data;
  // Stop polling once the analysis started for this view has landed.
  useEffect(() => {
    if (pending && v?.observed && new Date(v.observed.created_at) >= new Date(pending)) setPending(null);
  }, [pending, v?.observed]);
  useEffect(() => setMode("view"), [artworkId]);
  if (!v || !meta.data || v.artwork_id !== artworkId) return d.error ? <ErrorBox error={d.error} /> : null;
  const m = meta.data;
  const analyze = () =>
    act.run(async () => {
      const job = await send<Job>("POST", "/dna/analyze", { actor: operator, artwork_ids: [artworkId], again: Boolean(v.observed) });
      setPending(job.started_at ?? new Date().toISOString());
      setJobId(job.id);
    });
  const reset = () =>
    act.run(async () => {
      d.setData(await send<ArtworkDna>("POST", `/dna/artwork/${artworkId}/reset`, { actor: operator }));
    });
  const src: Source = { artwork_id: artworkId };
  const latest = v.revisions.reduce<{ revision: number; note: string } | null>((a, r) => (!a || r.revision > a.revision ? r : a), null);
  const restored = latest?.note === "restored the original analysis";
  return (
    <div className="mt-4 space-y-2" data-testid="dna-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-[11px] uppercase tracking-[0.14em] text-mute">Artwork DNA</div>
        {v.effective_source && (
          <Badge tone={v.effective_source === "edited" && !restored ? "gold" : "plain"}>{v.effective_source === "edited" && !restored ? `adjusted (rev ${v.edited?.revision})` : restored ? "as analysed (restored)" : "as analysed"}</Badge>
        )}
      </div>
      <ErrorBox error={act.error} />
      {!v.effective ? (
        <div className="rounded-md border border-line p-2 text-xs">
          <p>Not analysed yet. Analysis looks at the finished image (not the prompt) and describes its influences, textures, linework, palette, typography and more, with the visible evidence for each.</p>
          <div className="mt-2 flex items-center gap-2">
            <Button small tone="gold" disabled={!operator || act.busy || Boolean(pending) || quarantined} onClick={analyze}>
              {pending ? "Analysing…" : "Analyze"}
            </Button>
            <span className="text-mute">Uses one AI call on your plan.</span>
          </div>
        </div>
      ) : mode === "edit" ? (
        <DnaEditor
          meta={m}
          initial={v.effective}
          revision={v.edited?.revision ?? null}
          onCancel={() => setMode("view")}
          onSave={(profile, rev, note) =>
            act.run(async () => {
              d.setData(await send<ArtworkDna>("POST", `/dna/artwork/${artworkId}/edit`, { actor: operator, profile, expected_revision: rev, note }));
              setMode("view");
            })
          }
          busy={act.busy}
        />
      ) : (
        <>
          <ProfileBody profile={v.effective} meta={m} measured={v.observed?.measured} />
          <p className="text-[11px] text-mute">{NOTE}</p>
          {v.observed && (
            <p className="text-[11px] text-mute">
              Analysed {when(v.observed.created_at)} by {v.observed.backend}
              {v.observed.model ? ` ${v.observed.model}` : ""}
              {v.edited ? ` · adjusted by ${v.edited.updated_by}, ${when(v.edited.updated_at)} (the analysis is kept as it was)` : ""}
            </p>
          )}
          {v.observed?.profile.brief_match && <BriefMatch m={v.observed.profile.brief_match} />}
          {v.ip_basis !== "original" && <p className="text-xs text-warn">This piece has rights notes ({v.ip_basis}). New work keeps its look only, never its characters or marks.</p>}
          <div className="flex flex-wrap gap-1.5" data-testid="dna-actions">
            <Button small tone="gold" disabled={!operator || quarantined} onClick={() => setMode(mode === "generate" ? "view" : "generate")}>
              Generate using this style
            </Button>
            <Button small disabled={!operator} onClick={() => setMode("edit")}>
              Edit DNA
            </Button>
            <Link href={`/dna?tab=blend&a=${artworkId}`} className="rounded-md border border-line bg-coal px-2 py-1 text-xs hover:border-gold/60">
              Blend
            </Link>
            <Link href={`/dna?tab=compare&a=${artworkId}`} className="rounded-md border border-line bg-coal px-2 py-1 text-xs hover:border-gold/60">
              Compare
            </Link>
            <Button small disabled={!operator} onClick={() => setMode(mode === "style" ? "view" : "style")}>
              Save as style
            </Button>
            <Button small disabled={!operator} onClick={() => setMode(mode === "apply" ? "view" : "apply")}>
              Apply to project or brand
            </Button>
            <Button small tone="ghost" disabled={!operator || act.busy || Boolean(pending) || quarantined} onClick={analyze} title="Read the image again; earlier analyses are kept">
              {pending ? "Analysing…" : "Analyze again"}
            </Button>
            {v.edited && (
              <Button small tone="ghost" disabled={!operator || act.busy} onClick={reset} title="Go back to the analysed DNA; the edits stay in the history">
                Reset to analysed
              </Button>
            )}
          </div>
          {mode === "generate" && <GenerateForm meta={m} source={src} name={v.title} onClose={() => setMode("view")} />}
          {mode === "style" && <SaveStyleForm source={src} name={v.title} coverArtworkId={artworkId} onClose={() => setMode("view")} />}
          {mode === "apply" && <ApplyForm source={src} onClose={() => setMode("view")} />}
          <LineageView v={v} />
        </>
      )}
    </div>
  );
}

function LineageView({ v }: { v: ArtworkDna }) {
  const from = v.lineage.made_from;
  const used = v.lineage.used_for.filter((u) => u.artworks.length > 0 || u.run_id);
  if (!from.length && !used.length && v.revisions.length < 2) return null;
  return (
    <details className="text-xs" data-testid="dna-lineage">
      <summary className="cursor-pointer text-mute hover:text-gold">Style lineage and history</summary>
      {from.map((f) => (
        <div key={f.generation_id} className="mt-2 rounded-md border border-line p-2">
          <div>
            Made with the DNA of{" "}
            {f.source_artwork_id ? (
              <Link href={`/artwork?id=${f.source_artwork_id}`} className="text-gold hover:underline">
                {f.source_title ?? "an artwork"}
              </Link>
            ) : (
              <span className="text-gold">{f.profile_name ?? "a saved DNA"}</span>
            )}{" "}
            ({f.fidelity}) · kept {f.keep.join(", ")} · changed {f.change.join(", ")}
          </div>
          {f.blended_from.length > 0 && (
            <div className="text-mute">
              Blended from{" "}
              {f.blended_from.map((b, n) => (
                <span key={`${b.artwork_id ?? b.name}-${n}`}>
                  {n > 0 && ", "}
                  {b.artwork_id ? (
                    <Link href={`/artwork?id=${b.artwork_id}`} className="text-gold hover:underline">
                      {b.name || "an artwork"}
                    </Link>
                  ) : (
                    b.name || "a saved DNA"
                  )}
                </span>
              ))}
            </div>
          )}
          {f.comparison ? <ComparisonView c={f.comparison} /> : <p className="text-mute">Not compared yet: analyse this piece to see what was kept.</p>}
        </div>
      ))}
      {used.length > 0 && (
        <div className="mt-2">
          <div className="text-mute">Used as a style source for:</div>
          <ul className="list-disc pl-4">
            {used.map((u) => (
              <li key={u.generation_id}>
                {u.artworks.length ? (
                  u.artworks.map((a) => (
                    <Link key={a.artwork_id} href={`/artwork?id=${a.artwork_id}`} className="mr-2 text-gold hover:underline">
                      {a.title}
                    </Link>
                  ))
                ) : (
                  <span className="text-mute">results not analysed yet</span>
                )}
                {u.run_id && (
                  <Link href={`/generate?run=${u.run_id}`} className="text-mute hover:text-gold">
                    {" "}
                    (run, {when(u.created_at)})
                  </Link>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      {v.revisions.length > 0 && (
        <ul className="mt-2 text-mute">
          {v.revisions.map((r) => (
            <li key={r.revision}>
              rev {r.revision}: {r.note} · {r.created_by}, {when(r.created_at)}
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}

/** Edit DNA: sliders and % inputs that keep each category at 100%, locks, add, remove,
 * replace, exclude, randomize, copy a category from another artwork, guidelines. */
export function DnaEditor({
  meta,
  initial,
  revision,
  onSave,
  onCancel,
  busy,
  saveLabel = "Save adjusted DNA",
}: {
  meta: Meta;
  initial: Profile;
  revision: number | null;
  onSave: (p: Profile, revision: number | null, note: string) => void;
  onCancel: () => void;
  busy: boolean;
  saveLabel?: string;
}) {
  const { operator } = useOperator();
  const [p, setP] = useState<Profile>(() => JSON.parse(JSON.stringify(initial)) as Profile);
  const [note, setNote] = useState("");
  const [adding, setAdding] = useState<Record<string, string>>({});
  const [copyFrom, setCopyFrom] = useState("");
  const act = useAction();
  const picks = useData(() => get<Analysed[]>("/dna/analysed", { limit: 60 }), []);
  const setItems = (cat: string, items: Item[]) => setP((x) => ({ ...x, distributions: { ...x.distributions, [cat]: items } }));
  const randomize = (cat: string) =>
    act.run(async () => setP(await send<Profile>("POST", "/dna/randomize", { profile: p, category: cat })));
  const copy = (cat: string) =>
    act.run(async () => {
      if (!copyFrom) throw new Error("Pick an artwork to copy from first");
      setP(await send<Profile>("POST", "/dna/copy-category", { actor: operator, source: { artwork_id: copyFrom }, category: cat, profile: p }));
    });
  const exclude = (cat: string, label: string) =>
    setP((x) => {
      const ex = { ...(x.excluded ?? {}) };
      ex[cat] = Array.from(new Set([...(ex[cat] ?? []), label]));
      const items = normalize((x.distributions[cat] ?? []).filter((i) => i.label !== label));
      return { ...x, excluded: ex, distributions: { ...x.distributions, [cat]: items } };
    });
  const unexclude = (cat: string, label: string) =>
    setP((x) => ({ ...x, excluded: { ...(x.excluded ?? {}), [cat]: (x.excluded?.[cat] ?? []).filter((l) => l !== label) } }));
  return (
    <div className="space-y-3 rounded-md border border-gold/40 p-2" data-testid="dna-editor">
      <ErrorBox error={act.error} />
      <p className="text-[11px] text-mute">
        Each category always adds up to 100%: moving one slider shares the difference among the others. Locked items keep their value. Intensities are separate scores and do not affect each other.
      </p>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="text-mute">Copy a category from</span>
        <select className={input} value={copyFrom} onChange={(e) => setCopyFrom(e.target.value)} data-testid="dna-copy-from">
          <option value="">choose an analysed artwork…</option>
          {(picks.data ?? []).map((a) => (
            <option key={a.artwork_id} value={a.artwork_id}>
              {a.title}
            </option>
          ))}
        </select>
      </div>
      {meta.distributions.map((d) => {
        const items = p.distributions[d.key] ?? [];
        const ex = p.excluded?.[d.key] ?? [];
        return (
          <details key={d.key} open={d.beginner && items.length > 0} className="text-xs">
            <summary className="cursor-pointer">
              <span className="text-text">{d.label}</span> <span className="text-mute">{items.length ? `(${items.length})` : "(empty)"}</span>
            </summary>
            <div className="mt-1 space-y-1 pl-2">
              {items.map((i, n) => (
                <div key={`${d.key}-${n}`} className="flex flex-wrap items-center gap-1.5" data-testid={`dna-edit-${d.key}-${n}`}>
                  <input
                    className={cx(input, "w-36 py-0.5 text-xs")}
                    value={i.label}
                    aria-label={`${d.label} name`}
                    title="Rename to replace this characteristic"
                    onChange={(e) => setItems(d.key, items.map((x, k) => (k === n ? { ...x, label: e.target.value } : x)))}
                  />
                  <input type="range" min={0} max={100} value={i.share} aria-label={`${i.label} share`} onChange={(e) => setItems(d.key, setShare(items, n, Number(e.target.value)))} className="w-28 accent-[#c8a24a]" />
                  <input
                    type="number"
                    min={0}
                    max={100}
                    value={i.share}
                    aria-label={`${i.label} percent`}
                    onChange={(e) => setItems(d.key, setShare(items, n, Number(e.target.value)))}
                    className={cx(input, "w-14 py-0.5 text-xs")}
                  />
                  <span className="text-mute">%</span>
                  <label className="flex items-center gap-0.5" title="Keep this value when others move">
                    <input type="checkbox" checked={Boolean(i.locked)} onChange={(e) => setItems(d.key, items.map((x, k) => (k === n ? { ...x, locked: e.target.checked } : x)))} />
                    lock
                  </label>
                  <Button small tone="ghost" title="Remove (the rest re-balance)" onClick={() => setItems(d.key, normalize(items.filter((_, k) => k !== n)))}>
                    remove
                  </Button>
                  <Button small tone="ghost" title="Remove and never use it in work made from this DNA" onClick={() => exclude(d.key, i.label)}>
                    never use
                  </Button>
                </div>
              ))}
              <div className="flex flex-wrap items-center gap-1.5">
                <input
                  className={cx(input, "w-40 py-0.5 text-xs")}
                  placeholder={`Add ${d.label.toLowerCase()}`}
                  value={adding[d.key] ?? ""}
                  onChange={(e) => setAdding((a) => ({ ...a, [d.key]: e.target.value }))}
                />
                <Button
                  small
                  disabled={!(adding[d.key] ?? "").trim() || items.length >= 12}
                  onClick={() => {
                    setItems(d.key, normalize([...items, { label: (adding[d.key] ?? "").trim(), share: items.length ? 100 / (items.length + 1) : 100, confidence: null, evidence: "added by hand" }]));
                    setAdding((a) => ({ ...a, [d.key]: "" }));
                  }}
                >
                  Add
                </Button>
                <Button small tone="ghost" disabled={!items.length || act.busy} onClick={() => randomize(d.key)} title="Shuffle the unlocked shares">
                  Randomize
                </Button>
                <Button small tone="ghost" disabled={!copyFrom || act.busy} onClick={() => copy(d.key)}>
                  Copy from picked artwork
                </Button>
              </div>
              {ex.length > 0 && (
                <div className="flex flex-wrap gap-1 text-mute">
                  Never use:
                  {ex.map((l) => (
                    <button key={l} className="rounded border border-bad/40 px-1 text-bad" onClick={() => unexclude(d.key, l)} title="Allow again">
                      {l} ×
                    </button>
                  ))}
                </div>
              )}
            </div>
          </details>
        );
      })}
      <div className="text-xs">
        <div className="mb-1 text-text">Intensities</div>
        <div className="grid grid-cols-1 gap-1 sm:grid-cols-2">
          {meta.intensities.map((i) => {
            const cur = p.intensities[i.key];
            return (
              <div key={i.key} className="flex items-center gap-1.5" title={i.hint}>
                <span className="w-28 text-mute">{i.label}</span>
                <input
                  type="range"
                  min={0}
                  max={100}
                  value={cur?.value ?? 50}
                  aria-label={`${i.label} intensity`}
                  onChange={(e) => setP((x) => ({ ...x, intensities: { ...x.intensities, [i.key]: { ...(cur ?? { confidence: null, evidence: "set by hand" }), value: Number(e.target.value) } } }))}
                  className={cx("w-24 accent-[#c8a24a]", !cur && "opacity-40")}
                />
                <span className="w-7 tabular-nums">{cur ? cur.value : "–"}</span>
                {cur && (
                  <>
                    <label className="flex items-center gap-0.5">
                      <input type="checkbox" checked={Boolean(cur.locked)} onChange={(e) => setP((x) => ({ ...x, intensities: { ...x.intensities, [i.key]: { ...cur, locked: e.target.checked } } }))} />
                      lock
                    </label>
                    <button
                      className="text-mute hover:text-gold"
                      onClick={() =>
                        setP((x) => {
                          const next = { ...x.intensities };
                          delete next[i.key];
                          return { ...x, intensities: next };
                        })
                      }
                    >
                      ×
                    </button>
                  </>
                )}
              </div>
            );
          })}
        </div>
      </div>
      <div className="grid grid-cols-1 gap-1.5 text-xs sm:grid-cols-2">
        {(["typography", "color", "emotion", "notes"] as const).map((k) => (
          <label key={k} className="flex flex-col gap-0.5">
            <span className="text-mute">{k === "color" ? "Colour guidelines" : k === "notes" ? "Other notes" : `${k.charAt(0).toUpperCase()}${k.slice(1)} guidelines`}</span>
            <textarea
              className={cx(input, "min-h-[44px] text-xs")}
              maxLength={500}
              value={p.guidelines?.[k] ?? ""}
              onChange={(e) => setP((x) => ({ ...x, guidelines: { ...(x.guidelines ?? {}), [k]: e.target.value } }))}
            />
          </label>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <input className={cx(input, "w-56 text-xs")} placeholder="What changed (optional)" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} />
        <Button small tone="gold" disabled={!operator || busy} onClick={() => onSave(p, revision, note.trim() || "edited")}>
          {saveLabel}
        </Button>
        <Button small tone="ghost" onClick={() => setP(JSON.parse(JSON.stringify(initial)) as Profile)}>
          Undo changes
        </Button>
        <Button small tone="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

type GenerateResult = { generation_id: string; guidance: string; run: { id: string; status: string }; job: Job | null; message: string; notes: string[] };

/** Generate Using Artwork DNA: keep some characteristics, change others, choose how close. */
export function GenerateForm({
  meta,
  source,
  name,
  projectId,
  brandId,
  onClose,
}: {
  meta: Meta;
  source: Source;
  name: string;
  projectId?: string;
  brandId?: string;
  onClose: () => void;
}) {
  const { operator } = useOperator();
  const act = useAction();
  const [keep, setKeep] = useState<string[]>(meta.default_keep);
  const [change, setChange] = useState<string[]>(meta.default_change);
  const [fidelity, setFidelity] = useState("balanced");
  const [subject, setSubject] = useState("");
  const [quantity, setQuantity] = useState(2);
  const [project, setProject] = useState(projectId ?? "");
  const [quality, setQuality] = useState("balanced");
  const [preview, setPreview] = useState<string | null>(null);
  const [done, setDone] = useState<GenerateResult | null>(null);
  const projects = useData(() => get<ProjectSummary[]>("/projects", { status: "active" }), []);
  const groups = [...meta.groups.map((g) => ({ key: g.key, label: g.label, only: false })), ...meta.change_only.map((g) => ({ key: g.key, label: g.label, only: true }))];
  const toggle = (key: string, to: "keep" | "change" | "free") => {
    setKeep((k) => (to === "keep" ? Array.from(new Set([...k, key])) : k.filter((x) => x !== key)));
    setChange((c) => (to === "change" ? Array.from(new Set([...c, key])) : c.filter((x) => x !== key)));
  };
  const body = (start: boolean) => ({
    actor: operator,
    source,
    keep,
    change,
    fidelity,
    subject,
    quantity,
    project_id: project || null,
    brand_id: brandId ?? null,
    quality_mode: quality,
    start,
  });
  if (done)
    return (
      <div className="rounded-md border border-ok/40 p-2 text-xs" data-testid="dna-generate-done">
        <p className="text-ok">{done.message}</p>
        {done.notes.map((n) => (
          <p key={n} className="text-warn">
            {n}
          </p>
        ))}
        <p className="mt-1">
          <Link href={`/generate?run=${done.run.id}`} className="text-gold hover:underline">
            Open the run
          </Link>{" "}
          · when it finishes, each new piece is analysed and compared with what was asked.
        </p>
        <Button small tone="ghost" onClick={onClose}>
          Close
        </Button>
      </div>
    );
  return (
    <div className="space-y-2 rounded-md border border-gold/40 p-2 text-xs" data-testid="dna-generate">
      <div className="text-text">New work in the style of {name}</div>
      <ErrorBox error={act.error} />
      <table className="w-full">
        <thead>
          <tr className="text-mute">
            <th className="text-left font-normal">Characteristic</th>
            <th className="font-normal">Keep</th>
            <th className="font-normal">Change</th>
            <th className="font-normal">Free</th>
          </tr>
        </thead>
        <tbody>
          {groups.map((g) => {
            const state = keep.includes(g.key) ? "keep" : change.includes(g.key) ? "change" : "free";
            return (
              <tr key={g.key}>
                <td>{g.label}</td>
                {(["keep", "change", "free"] as const).map((s) => (
                  <td key={s} className="text-center">
                    <input
                      type="radio"
                      className="accent-[#c8a24a]"
                      name={`dna-${g.key}`}
                      aria-label={`${s} ${g.label}`}
                      disabled={s === "keep" && g.only}
                      checked={state === s}
                      onChange={() => toggle(g.key, s)}
                    />
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="flex flex-wrap gap-3">
        {meta.fidelity.map((f) => (
          <label key={f.key} className="flex items-start gap-1" title={f.hint}>
            <input type="radio" className="accent-[#c8a24a]" name="dna-fidelity" checked={fidelity === f.key} onChange={() => setFidelity(f.key)} />
            <span>{f.label}</span>
          </label>
        ))}
      </div>
      <textarea className={cx(input, "w-full text-xs")} maxLength={1500} placeholder="New subject or idea (optional; left empty, the AI picks a fresh subject)" value={subject} onChange={(e) => setSubject(e.target.value)} />
      <div className="flex flex-wrap items-center gap-2">
        <label>
          Pieces{" "}
          <input type="number" min={1} max={8} value={quantity} onChange={(e) => setQuantity(Math.max(1, Math.min(8, Number(e.target.value) || 1)))} className={cx(input, "w-14 py-0.5 text-xs")} />
        </label>
        <select className={cx(input, "text-xs")} value={quality} onChange={(e) => setQuality(e.target.value)} aria-label="Quality mode">
          {QUALITY_MODES.map((q) => (
            <option key={q.value} value={q.value}>
              {q.label}
            </option>
          ))}
        </select>
        {!brandId && (
          <select className={cx(input, "text-xs")} value={project} onChange={(e) => setProject(e.target.value)} aria-label="Project">
            <option value="">new collection</option>
            {(projects.data ?? []).map((pr) => (
              <option key={pr.id} value={pr.id}>
                {pr.name}
              </option>
            ))}
          </select>
        )}
      </div>
      {preview && <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-ink p-2 text-[11px] text-mute" data-testid="dna-guidance">{preview}</pre>}
      <div className="flex flex-wrap gap-2">
        <Button small disabled={!operator || act.busy} onClick={() => act.run(async () => setPreview((await send<{ guidance: string }>("POST", "/dna/generate/preview", body(false))).guidance))}>
          Show the guidance
        </Button>
        <Button small tone="gold" disabled={!operator || act.busy || keep.length === 0} onClick={() => act.run(async () => setDone(await send<GenerateResult>("POST", "/dna/generate", body(true))))}>
          Generate {quantity}
        </Button>
        <Button small tone="ghost" onClick={onClose}>
          Cancel
        </Button>
      </div>
      <p className="text-[11px] text-mute">Uses your normal generation limits, exclusions and rights checks. The source image is never copied: only the kept characteristics carry over.</p>
    </div>
  );
}

/** Save DNA as a reusable style in the shared style library. */
export function SaveStyleForm({ source, profile, name, coverArtworkId, onClose }: { source: Source; profile?: Profile; name: string; coverArtworkId?: string; onClose: () => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [title, setTitle] = useState(`${name} style`.slice(0, 80));
  const [desc, setDesc] = useState("");
  const [saved, setSaved] = useState<{ preset_id: string; picks: number; created_styles: string[] } | null>(null);
  if (saved)
    return (
      <div className="rounded-md border border-ok/40 p-2 text-xs" data-testid="dna-style-saved">
        Saved “{title}” with {saved.picks} style picks{saved.created_styles.length ? ` (new library entries: ${saved.created_styles.join(", ")})` : ""}. It can now be chosen wherever styles are picked.
        <Button small tone="ghost" onClick={onClose}>
          Close
        </Button>
      </div>
    );
  return (
    <div className="space-y-1.5 rounded-md border border-gold/40 p-2 text-xs" data-testid="dna-save-style">
      <ErrorBox error={act.error} />
      <input className={cx(input, "w-full text-xs")} value={title} maxLength={80} onChange={(e) => setTitle(e.target.value)} aria-label="Style name" />
      <textarea className={cx(input, "w-full text-xs")} value={desc} maxLength={600} placeholder="Description (optional)" onChange={(e) => setDesc(e.target.value)} />
      <div className="flex gap-2">
        <Button
          small
          tone="gold"
          disabled={!operator || act.busy || title.trim().length < 2}
          onClick={() =>
            act.run(async () =>
              setSaved(await send("POST", "/dna/save-style", { actor: operator, source, profile: profile ?? null, name: title.trim(), description: desc, cover_artwork_id: coverArtworkId ?? null })),
            )
          }
        >
          Save style
        </Button>
        <Button small tone="ghost" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

/** Make this DNA a project's or brand's DNA (a signature by default). */
export function ApplyForm({ source, onClose }: { source: Source; onClose: () => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const projects = useData(() => get<ProjectSummary[]>("/projects", { status: "active" }), []);
  const brands = useData(() => get<BrandSummary[]>("/brands"), []);
  const [target, setTarget] = useState("");
  const [signature, setSignature] = useState(true);
  const [done, setDone] = useState("");
  if (done)
    return (
      <div className="rounded-md border border-ok/40 p-2 text-xs">
        {done}{" "}
        <Button small tone="ghost" onClick={onClose}>
          Close
        </Button>
      </div>
    );
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border border-gold/40 p-2 text-xs" data-testid="dna-apply">
      <ErrorBox error={act.error} />
      <select className={cx(input, "text-xs")} value={target} onChange={(e) => setTarget(e.target.value)} aria-label="Apply to">
        <option value="">choose a project or brand…</option>
        <optgroup label="Projects">
          {(projects.data ?? []).map((p) => (
            <option key={p.id} value={`project:${p.id}`}>
              {p.name}
            </option>
          ))}
        </optgroup>
        <optgroup label="Brands">
          {(brands.data ?? []).map((b) => (
            <option key={b.id} value={`brand:${b.id}`}>
              {b.name}
            </option>
          ))}
        </optgroup>
      </select>
      <label className="flex items-center gap-1" title="The signature DNA is the one offered first for that project or brand">
        <input type="checkbox" checked={signature} onChange={(e) => setSignature(e.target.checked)} /> as its signature
      </label>
      <Button
        small
        tone="gold"
        disabled={!operator || !target || act.busy}
        onClick={() =>
          act.run(async () => {
            const [kind, id] = target.split(":");
            await send("POST", "/dna/apply", { actor: operator, source, signature, [kind === "project" ? "project_id" : "brand_id"]: id });
            setDone(`Applied. See it on the ${kind}'s page under its DNA.`);
          })
        }
      >
        Apply
      </Button>
      <Button small tone="ghost" onClick={onClose}>
        Cancel
      </Button>
    </div>
  );
}

type GroupDna = {
  report: {
    pieces: number;
    members: number;
    not_analysed: number;
    signature: { category: string; label: string; pieces: number; mean_share: number }[];
    differences: { category: string; label: string; pieces: number; mean_share: number }[];
    intensities: Record<string, { mean: number; min: number; max: number; consistent: boolean }>;
    unexplored: { category: string; label: string; hint: string }[];
    profile: Profile;
  };
  working: ProfileView | null;
  signature: ProfileView | null;
};

/** Project or brand DNA: what the pieces share, what differs, what is unexplored. */
export function GroupDnaCard({ projectId, brandId, name }: { projectId?: string; brandId?: string; name: string }) {
  const { operator } = useOperator();
  const meta = useMeta();
  const path = projectId ? `/dna/project/${projectId}` : `/dna/brand/${brandId}`;
  const g = useData(() => get<GroupDna>(path), [path]);
  const act = useAction();
  const [gen, setGen] = useState(false);
  // The analysis job started from this card: watched until it ends, then the report reloads.
  const [jobId, setJobId] = useState<string | null>(null);
  const analysing = jobId !== null;
  const reloadGroup = g.reload;
  useEffect(() => {
    if (!jobId) return;
    let stop = false;
    const tick = async () => {
      try {
        const jobs = await get<Job[]>("/jobs");
        const job = jobs.find((j) => j.id === jobId);
        await reloadGroup();
        if (!stop && (!job || job.state !== "running")) setJobId(null);
      } catch {
        if (!stop) setJobId(null);
      }
    };
    const t = setInterval(() => void tick(), 5000);
    return () => {
      stop = true;
      clearInterval(t);
    };
  }, [jobId, reloadGroup]);
  const v = g.data;
  if (!v || !meta.data) return g.error ? <ErrorBox error={g.error} /> : null;
  const r = v.report;
  const build = (signature: boolean) => act.run(async () => g.setData(await send<GroupDna>("POST", `${path}/build`, { actor: operator, signature })));
  const current = v.signature ?? v.working;
  return (
    <div className="space-y-2 text-xs" data-testid="group-dna">
      <ErrorBox error={act.error} />
      <p className="text-mute">
        {r.pieces} of {r.members} pieces analysed
        {r.not_analysed > 0 ? ` · ${r.not_analysed} not yet` : ""}
        {v.signature ? ` · signature DNA saved by ${v.signature.updated_by}, ${when(v.signature.updated_at)}` : ""}
      </p>
      {r.pieces === 0 ? (
        <p>Analyse the pieces to see this {projectId ? "project" : "brand"}&apos;s shared look.</p>
      ) : (
        <>
          {r.signature.length > 0 && (
            <div>
              <div className="text-text">Shared characteristics</div>
              <div className="mt-1 flex flex-wrap gap-1">
                {r.signature.map((s) => (
                  <Badge key={`${s.category}:${s.label}`} tone="gold">
                    {s.label} · {s.pieces}/{r.pieces}
                  </Badge>
                ))}
              </div>
            </div>
          )}
          {r.differences.length > 0 && (
            <div>
              <div className="text-text">Where pieces differ</div>
              <p className="text-mute">{r.differences.map((d) => d.label).join(", ")}</p>
            </div>
          )}
          {Object.keys(r.intensities).length > 0 && (
            <div className="grid grid-cols-2 gap-x-3">
              {meta.data.intensities
                .filter((i) => r.intensities[i.key])
                .map((i) => {
                  const s = r.intensities[i.key]!;
                  return (
                    <div key={i.key} className="flex justify-between">
                      <span className="text-mute">{i.label}</span>
                      <span className={s.consistent ? "" : "text-warn"}>
                        {s.mean} ({s.min}–{s.max})
                      </span>
                    </div>
                  );
                })}
            </div>
          )}
          {r.unexplored.length > 0 && <p className="text-mute">Unexplored: {r.unexplored.map((u) => `${u.label} (${u.hint})`).join("; ")}</p>}
        </>
      )}
      <div className="flex flex-wrap gap-1.5">
        {r.not_analysed > 0 && projectId && (
          <Button
            small
            disabled={!operator || act.busy || analysing}
            onClick={() =>
              act.run(async () => {
                const job = await send<Job>("POST", "/dna/analyze", { actor: operator, project_id: projectId });
                setJobId(job.id);
              })
            }
          >
            {analysing ? "Analysing…" : `Analyse ${Math.min(r.not_analysed, 24)} pieces`}
          </Button>
        )}
        {r.pieces > 0 && (
          <>
            <Button small disabled={!operator || act.busy} onClick={() => build(false)}>
              Save as working DNA
            </Button>
            <Button small tone="gold" disabled={!operator || act.busy} onClick={() => build(true)}>
              Make it the signature
            </Button>
          </>
        )}
        {current && (
          <Button small disabled={!operator} onClick={() => setGen(!gen)}>
            Generate in this DNA
          </Button>
        )}
        <Link href={`/dna?tab=saved`} className="rounded-md px-2 py-1 text-mute hover:text-gold">
          Edit saved DNA
        </Link>
      </div>
      {gen && current && <GenerateForm meta={meta.data} source={{ profile_id: current.id }} name={name} projectId={projectId} brandId={brandId} onClose={() => setGen(false)} />}
      <p className="text-[11px] text-mute">A signature describes what the work has in common. It is offered, never forced: runs only use it when you choose it, and a third of every batch stays exploratory.</p>
    </div>
  );
}

/** A picker of analysed artwork with thumbnails. */
export function AnalysedPicker({ chosen, onPick, max = 6 }: { chosen: string[]; onPick: (a: Analysed) => void; max?: number }) {
  const [q, setQ] = useState("");
  const list = useData(() => get<Analysed[]>("/dna/analysed", { q, limit: 48 }), [q]);
  return (
    <div className="text-xs">
      <input className={cx(input, "mb-2 w-64 text-xs")} placeholder="Filter by title or trait" value={q} onChange={(e) => setQ(e.target.value)} />
      {list.data && list.data.length === 0 && <p className="text-mute">No analysed artwork yet. Open a piece and press Analyze.</p>}
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-6" data-testid="dna-picker">
        {(list.data ?? []).map((a) => (
          <button
            key={a.artwork_id}
            disabled={chosen.includes(a.artwork_id) || chosen.length >= max}
            onClick={() => onPick(a)}
            className={cx("rounded border border-line p-1 text-left hover:border-gold/60 disabled:opacity-40", chosen.includes(a.artwork_id) && "border-gold")}
            title={a.top.join(", ")}
          >
            {a.image && <img src={assetUrl(a.image)} alt="" className="art-surface aspect-square w-full rounded object-cover" />}
            <div className="mt-0.5 truncate">{a.title}</div>
          </button>
        ))}
      </div>
    </div>
  );
}
