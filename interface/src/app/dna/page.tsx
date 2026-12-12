"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { assetUrl, get, send } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, cx, input, when } from "@/components/ui";
import { AnalysedPicker, DnaEditor, GenerateForm, ProfileBody, SaveStyleForm, useMeta } from "@/components/Dna";
import type { Analysed, Conflict, Meta, Profile, ProfileView, Revision } from "@/lib/dna";

const TABS = [
  { key: "search", label: "Search by DNA" },
  { key: "compare", label: "Compare" },
  { key: "blend", label: "Blend" },
  { key: "saved", label: "Saved DNA" },
  { key: "preferences", label: "What we like" },
] as const;
type Tab = (typeof TABS)[number]["key"];

type Term = { kind: "trait" | "intensity"; category: string; label: string; min_share: number; intensity: string; min: number; max: number };
type Hit = { artwork_id: string; title: string; score: number; top: string[]; image: string | null };

function SearchTab({ meta }: { meta: Meta }) {
  const blank: Term = { kind: "trait", category: "", label: "", min_share: 1, intensity: meta.intensities[0]?.key ?? "contrast", min: 60, max: 100 };
  const [terms, setTerms] = useState<Term[]>([{ ...blank }]);
  const [res, setRes] = useState<{ hits: Hit[]; analysed: number } | null>(null);
  const act = useAction();
  const set = (n: number, t: Partial<Term>) => setTerms((xs) => xs.map((x, k) => (k === n ? { ...x, ...t } : x)));
  const run = () =>
    act.run(async () => {
      const body = terms
        .filter((t) => t.kind === "intensity" || t.label.trim())
        .map((t) => (t.kind === "intensity" ? { intensity: t.intensity, min: t.min, max: t.max } : { category: t.category || null, text: t.label.trim(), min_share: t.min_share }));
      if (!body.length) throw new Error("Add at least one characteristic");
      setRes(await send("POST", "/dna/search", { terms: body }));
    });
  return (
    <Card title="Find artwork by its DNA">
      <p className="mb-2 text-xs text-mute">Every condition must match, for example: contrast at least 70, textures containing “distressed”, typography containing “gothic”, symbolism at least 60.</p>
      <ErrorBox error={act.error} />
      <div className="space-y-1.5 text-xs" data-testid="dna-search-terms">
        {terms.map((t, n) => (
          <div key={n} className="flex flex-wrap items-center gap-1.5">
            <select className={cx(input, "text-xs")} value={t.kind} onChange={(e) => set(n, { kind: e.target.value as Term["kind"] })} aria-label="Condition type">
              <option value="trait">characteristic</option>
              <option value="intensity">intensity</option>
            </select>
            {t.kind === "trait" ? (
              <>
                <select className={cx(input, "text-xs")} value={t.category} onChange={(e) => set(n, { category: e.target.value })} aria-label="Category">
                  <option value="">any category</option>
                  {meta.distributions.map((d) => (
                    <option key={d.key} value={d.key}>
                      {d.label}
                    </option>
                  ))}
                </select>
                <input className={cx(input, "w-40 text-xs")} placeholder="e.g. distressed ink" value={t.label} onChange={(e) => set(n, { label: e.target.value })} aria-label="Characteristic" />
                <label>
                  at least <input type="number" min={1} max={100} value={t.min_share} onChange={(e) => set(n, { min_share: Number(e.target.value) || 1 })} className={cx(input, "w-14 py-0.5 text-xs")} />%
                </label>
              </>
            ) : (
              <>
                <select className={cx(input, "text-xs")} value={t.intensity} onChange={(e) => set(n, { intensity: e.target.value })} aria-label="Intensity">
                  {meta.intensities.map((i) => (
                    <option key={i.key} value={i.key}>
                      {i.label}
                    </option>
                  ))}
                </select>
                <label>
                  from <input type="number" min={0} max={100} value={t.min} onChange={(e) => set(n, { min: Number(e.target.value) })} className={cx(input, "w-14 py-0.5 text-xs")} />
                </label>
                <label>
                  to <input type="number" min={0} max={100} value={t.max} onChange={(e) => set(n, { max: Number(e.target.value) })} className={cx(input, "w-14 py-0.5 text-xs")} />
                </label>
              </>
            )}
            {terms.length > 1 && (
              <Button small tone="ghost" onClick={() => setTerms((xs) => xs.filter((_, k) => k !== n))}>
                remove
              </Button>
            )}
          </div>
        ))}
      </div>
      <div className="mt-2 flex gap-2">
        <Button small disabled={terms.length >= 10} onClick={() => setTerms((xs) => [...xs, { ...blank }])}>
          Add condition
        </Button>
        <Button small tone="gold" disabled={act.busy} onClick={run}>
          Search
        </Button>
      </div>
      {res && (
        <div className="mt-3">
          <p className="text-xs text-mute">
            {res.hits.length} match{res.hits.length === 1 ? "" : "es"} among {res.analysed} analysed pieces.
          </p>
          <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4" data-testid="dna-search-results">
            {res.hits.map((h) => (
              <Link key={h.artwork_id} href={`/artwork?id=${h.artwork_id}`} className="rounded border border-line p-1 text-xs hover:border-gold/60">
                {h.image && <img src={assetUrl(h.image)} alt="" className="art-surface aspect-square w-full rounded object-cover" />}
                <div className="mt-1 truncate text-text">{h.title}</div>
                <div className="truncate text-mute">{h.top.join(" · ")}</div>
              </Link>
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}

type CompareOut = {
  ids: string[];
  distributions: Record<string, Record<string, (number | null)[]>>;
  intensities: Record<string, (number | null)[]>;
  similarity: { a: string; b: string; overall: number; by_group: Record<string, number> }[];
  summaries: string[];
};

function CompareTab({ meta, first }: { meta: Meta; first: string | null }) {
  const [chosen, setChosen] = useState<Analysed[]>([]);
  const [out, setOut] = useState<CompareOut | null>(null);
  const act = useAction();
  const seed = useData(() => (first ? get<Analysed[]>("/dna/analysed", { limit: 200 }) : Promise.resolve([] as Analysed[])), [first]);
  useEffect(() => {
    const a = seed.data?.find((x) => x.artwork_id === first);
    if (a) setChosen((c) => (c.some((x) => x.artwork_id === a.artwork_id) ? c : [a, ...c]));
  }, [seed.data, first]);
  const run = () => act.run(async () => setOut(await send<CompareOut>("POST", "/dna/compare", { items: chosen.map((c) => ({ artwork_id: c.artwork_id })) })));
  const groupLabel = Object.fromEntries(meta.groups.map((g) => [g.key, g.label]));
  return (
    <Card title="Compare artwork side by side">
      <ErrorBox error={act.error} />
      <div className="mb-2 flex flex-wrap gap-1 text-xs">
        {chosen.map((c) => (
          <button key={c.artwork_id} className="rounded border border-gold/50 px-1.5 text-gold" onClick={() => setChosen((x) => x.filter((y) => y.artwork_id !== c.artwork_id))}>
            {c.title} ×
          </button>
        ))}
        <Button small tone="gold" disabled={chosen.length < 2 || act.busy} onClick={run}>
          Compare {chosen.length}
        </Button>
        {chosen.length < 2 && <span className="text-mute">Pick 2 to 6 analysed pieces below.</span>}
      </div>
      <AnalysedPicker chosen={chosen.map((c) => c.artwork_id)} onPick={(a) => setChosen((c) => [...c, a])} />
      {out && (
        <div className="mt-4 space-y-3 text-xs" data-testid="dna-compare">
          <div>
            {out.similarity.map((s) => (
              <div key={`${s.a}-${s.b}`} className="mb-1">
                <span className="text-text">
                  {s.a} ↔ {s.b}: {Math.round(s.overall * 100)}% similar
                </span>
                <span className="text-mute">
                  {" "}
                  ·{" "}
                  {Object.entries(s.by_group)
                    .filter(([, v]) => v > 0)
                    .sort((a, b) => b[1] - a[1])
                    .slice(0, 5)
                    .map(([g, v]) => `${groupLabel[g] ?? g} ${Math.round(v * 100)}%`)
                    .join(", ")}
                </span>
              </div>
            ))}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  <th className="text-left font-normal text-mute">Characteristic</th>
                  {out.ids.map((n) => (
                    <th key={n} className="font-normal text-gold">
                      {n}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {meta.intensities
                  .filter((i) => out.intensities[i.key])
                  .map((i) => (
                    <tr key={i.key} className="border-t border-line/50">
                      <td className="text-mute">{i.label}</td>
                      {out.intensities[i.key]!.map((v, k) => (
                        <td key={k} className="text-center tabular-nums">
                          {v ?? "–"}
                        </td>
                      ))}
                    </tr>
                  ))}
                {meta.distributions
                  .filter((d) => out.distributions[d.key])
                  .map((d) => (
                    <FragmentRows key={d.key} label={d.label} rows={out.distributions[d.key]!} />
                  ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </Card>
  );
}

function FragmentRows({ label, rows }: { label: string; rows: Record<string, (number | null)[]> }) {
  return (
    <>
      <tr>
        <td colSpan={99} className="pt-2 text-[11px] uppercase tracking-[0.12em] text-mute">
          {label}
        </td>
      </tr>
      {Object.entries(rows)
        .slice(0, 6)
        .map(([l, vals]) => (
          <tr key={l} className="border-t border-line/30">
            <td>{l}</td>
            {vals.map((v, k) => (
              <td key={k} className={cx("text-center tabular-nums", v == null && "text-mute")}>
                {v == null ? "–" : `${Math.round(v)}%`}
              </td>
            ))}
          </tr>
        ))}
    </>
  );
}

type BlendSrc = { artwork_id: string; title: string; weight: number; only: string[] };
type BlendOut = { profile: Profile; conflicts: Conflict[]; provenance: Record<string, string[]>; notes: string[] };

function BlendTab({ meta, first }: { meta: Meta; first: string | null }) {
  const { operator } = useOperator();
  const [srcs, setSrcs] = useState<BlendSrc[]>([]);
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [out, setOut] = useState<BlendOut | null>(null);
  const [name, setName] = useState("");
  const [saved, setSaved] = useState<ProfileView | null>(null);
  const [next, setNext] = useState<"" | "generate" | "style">("");
  const act = useAction();
  // Any change to the inputs makes the saved blend (and actions built on it) stale.
  const inputs = JSON.stringify([srcs, choices]);
  useEffect(() => {
    setSaved(null);
    setNext("");
  }, [inputs]);
  const sourceKey = JSON.stringify(srcs);
  useEffect(() => setOut(null), [sourceKey]);
  const seed = useData(() => (first ? get<Analysed[]>("/dna/analysed", { limit: 200 }) : Promise.resolve([] as Analysed[])), [first]);
  useEffect(() => {
    const a = seed.data?.find((x) => x.artwork_id === first);
    if (a) setSrcs((s) => (s.some((x) => x.artwork_id === a.artwork_id) ? s : [{ artwork_id: a.artwork_id, title: a.title, weight: 50, only: [] }, ...s]));
  }, [seed.data, first]);
  const body = () => ({ sources: srcs.map((s) => ({ artwork_id: s.artwork_id, weight: s.weight, only: s.only })), choices });
  const preview = () => act.run(async () => setOut(await send<BlendOut>("POST", "/dna/blend/preview", body())));
  const set = (n: number, s: Partial<BlendSrc>) => setSrcs((xs) => xs.map((x, k) => (k === n ? { ...x, ...s } : x)));
  const cats = [...meta.distributions.map((d) => ({ key: d.key, label: d.label })), ...meta.intensities.map((i) => ({ key: `i:${i.key}`, label: i.label }))];
  return (
    <Card title="Blend the DNA of several pieces">
      <p className="mb-2 text-xs text-mute">Give each piece a weight, or take only some characteristics from it (for example the textures from one and the typography from another). Clashing choices are listed for you to decide.</p>
      <ErrorBox error={act.error} />
      <div className="space-y-2 text-xs" data-testid="dna-blend-sources">
        {srcs.map((s, n) => (
          <div key={s.artwork_id} className="rounded border border-line p-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-gold">{s.title}</span>
              <input type="range" min={0} max={100} value={s.weight} onChange={(e) => set(n, { weight: Number(e.target.value) })} aria-label={`${s.title} weight`} className="w-32 accent-[#c8a24a]" />
              <span className="tabular-nums">{s.weight}</span>
              <Button small tone="ghost" onClick={() => setSrcs((xs) => xs.filter((_, k) => k !== n))}>
                remove
              </Button>
            </div>
            <details className="mt-1">
              <summary className="cursor-pointer text-mute">{s.only.length ? `Only: ${s.only.length} characteristics` : "Every characteristic"}</summary>
              <div className="mt-1 flex flex-wrap gap-2">
                {cats.map((c) => (
                  <label key={c.key} className="flex items-center gap-0.5">
                    <input type="checkbox" checked={s.only.includes(c.key)} onChange={(e) => set(n, { only: e.target.checked ? [...s.only, c.key] : s.only.filter((x) => x !== c.key) })} />
                    {c.label}
                  </label>
                ))}
              </div>
            </details>
          </div>
        ))}
      </div>
      <div className="my-2 flex flex-wrap gap-2">
        <Button small tone="gold" disabled={srcs.length < 1 || act.busy} onClick={preview}>
          Preview blend
        </Button>
      </div>
      <AnalysedPicker chosen={srcs.map((s) => s.artwork_id)} max={8} onPick={(a) => setSrcs((s) => [...s, { artwork_id: a.artwork_id, title: a.title, weight: 50, only: [] }])} />
      {out && (
        <div className="mt-4 space-y-2" data-testid="dna-blend-preview">
          {out.conflicts.length > 0 && (
            <div className="rounded-md border border-warn/50 p-2 text-xs">
              <div className="text-warn">Conflicts to decide</div>
              {out.conflicts.map((c) => (
                <div key={c.key} className="mt-1 flex flex-wrap items-center gap-2">
                  <span>{c.label}</span>
                  {c.detail && <span className="text-mute">{c.detail}</span>}
                  <select className={cx(input, "text-xs")} value={choices[c.key] ?? ""} onChange={(e) => setChoices((x) => ({ ...x, [c.key]: e.target.value }))} aria-label={`Resolve ${c.label}`}>
                    <option value="">leave as averaged</option>
                    {c.options.map((o) => (
                      <option key={o} value={o}>
                        {o}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
              <Button small onClick={preview} disabled={act.busy}>
                Apply choices
              </Button>
            </div>
          )}
          {out.notes.length > 0 && <p className="text-xs text-mute">{out.notes.join(" ")}</p>}
          <ProfileBody profile={out.profile} meta={meta} />
          {saved ? (
            <div className="space-y-2 text-xs">
              <p className="text-ok">Saved “{saved.name}”.</p>
              <div className="flex gap-2">
                <Button small tone="gold" onClick={() => setNext("generate")}>
                  Generate using the blend
                </Button>
                <Button small onClick={() => setNext("style")}>
                  Save as style
                </Button>
              </div>
              {next === "generate" && <GenerateForm meta={meta} source={{ profile_id: saved.id }} name={saved.name} onClose={() => setNext("")} />}
              {next === "style" && <SaveStyleForm source={{ profile_id: saved.id }} name={saved.name} onClose={() => setNext("")} />}
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <input className={cx(input, "w-56 text-xs")} placeholder="Name the blend" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
              <Button
                small
                tone="gold"
                disabled={!operator || !name.trim() || act.busy}
                onClick={() =>
                  act.run(async () => {
                    const r = await send<{ profile: ProfileView }>("POST", "/dna/blend", { ...body(), actor: operator, name: name.trim() });
                    setSaved(r.profile);
                  })
                }
              >
                Save blend
              </Button>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

type ProfileDetail = { profile: ProfileView; revisions: Revision[] };
const KIND_LABEL: Record<string, string> = { artwork: "Adjusted artwork DNA", blend: "Blends", project: "Project DNA", brand: "Brand DNA", style: "Saved styles", preference: "Preference profiles" };

function SavedTab({ meta }: { meta: Meta }) {
  const { operator } = useOperator();
  const [kind, setKind] = useState("");
  const [archived, setArchived] = useState(false);
  const list = useData(() => get<ProfileView[]>("/dna/profiles", { kind: kind || undefined, include_archived: archived ? "true" : undefined }), [kind, archived]);
  const [open, setOpen] = useState<string | null>(null);
  const detail = useData(() => (open ? get<ProfileDetail>(`/dna/profiles/${open}`) : Promise.resolve(null)), [open]);
  const [mode, setMode] = useState<"" | "edit" | "generate" | "style">("");
  const act = useAction();
  const d = detail.data;
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_1.4fr]">
      <Card title="Saved DNA">
        <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
          <select className={cx(input, "text-xs")} value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Kind">
            <option value="">all kinds</option>
            {Object.entries(KIND_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <label className="flex items-center gap-1">
            <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> show archived
          </label>
        </div>
        {list.data?.length === 0 && <Empty>Nothing saved yet. Edit an artwork&apos;s DNA, blend pieces, or build a project&apos;s DNA.</Empty>}
        <ul className="space-y-1 text-sm" data-testid="dna-profiles">
          {(list.data ?? []).map((p) => (
            <li key={p.id}>
              <button
                className={cx("w-full rounded px-2 py-1 text-left hover:bg-coal", open === p.id && "bg-coal")}
                onClick={() => {
                  setOpen(p.id);
                  setMode("");
                }}
              >
                <span className="text-text">{p.name}</span> <Badge>{p.kind}</Badge> {p.signature && <Badge tone="gold">signature</Badge>} {p.status !== "active" && <Badge tone="warn">{p.status}</Badge>}
                <div className="text-[11px] text-mute">
                  rev {p.revision} · {p.updated_by}, {when(p.updated_at)}
                </div>
              </button>
            </li>
          ))}
        </ul>
      </Card>
      <Card title={d ? d.profile.name : "Choose a saved DNA"}>
        {!open ? (
          <p className="text-xs text-mute">Pick one on the left to view, edit, restore an earlier revision, generate with it or save it as a style.</p>
        ) : !d || d.profile.id !== open ? (
          <Loading />
        ) : mode === "edit" ? (
          <div className="space-y-2">
            <ErrorBox error={act.error} />
            <DnaEditor
            meta={meta}
            initial={d.profile.profile}
            revision={d.profile.revision}
            busy={act.busy}
            onCancel={() => setMode("")}
            onSave={(profile, rev, note) =>
              act.run(async () => {
                detail.setData(await send<ProfileDetail>("PUT", `/dna/profiles/${open}`, { actor: operator, profile, expected_revision: rev, note }));
                setMode("");
                void list.reload();
              })
            }
          />
          </div>
        ) : (
          <div className="space-y-3">
            <ErrorBox error={act.error} />
            {d.profile.description && <p className="text-sm">{d.profile.description}</p>}
            <ProfileBody profile={d.profile.profile} meta={meta} />
            <div className="flex flex-wrap gap-1.5">
              <Button small tone="gold" disabled={!operator} onClick={() => setMode("generate")}>
                Generate using this DNA
              </Button>
              <Button small disabled={!operator} onClick={() => setMode("edit")}>
                Edit
              </Button>
              {d.profile.kind !== "style" && (
                <Button small disabled={!operator} onClick={() => setMode("style")}>
                  Save as style
                </Button>
              )}
              <Button
                small
                tone="ghost"
                disabled={!operator || act.busy}
                onClick={() =>
                  act.run(async () => {
                    detail.setData(await send<ProfileDetail>("POST", `/dna/profiles/${open}/archive`, { actor: operator, archived: d.profile.status !== "archived" }));
                    void list.reload();
                  })
                }
              >
                {d.profile.status === "archived" ? "Restore from archive" : "Archive"}
              </Button>
            </div>
            {mode === "generate" && <GenerateForm meta={meta} source={{ profile_id: d.profile.id }} name={d.profile.name} projectId={d.profile.project_id ?? undefined} brandId={d.profile.brand_id ?? undefined} onClose={() => setMode("")} />}
            {mode === "style" && <SaveStyleForm source={{ profile_id: d.profile.id }} name={d.profile.name} onClose={() => setMode("")} />}
            {d.revisions.length > 0 && (
              <details className="text-xs" open>
                <summary className="cursor-pointer text-mute">Revisions</summary>
                <ul className="mt-1 space-y-0.5">
                  {d.revisions.map((r) => (
                    <li key={r.revision} className="flex flex-wrap items-center gap-2">
                      <span>
                        rev {r.revision}: {r.note} · {r.created_by}, {when(r.created_at)}
                      </span>
                      {r.revision !== d.profile.revision && (
                        <Button
                          small
                          tone="ghost"
                          disabled={!operator || act.busy}
                          onClick={() => act.run(async () => detail.setData(await send<ProfileDetail>("POST", `/dna/profiles/${open}/restore`, { actor: operator, revision: r.revision })))}
                        >
                          restore
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        )}
      </Card>
    </div>
  );
}

type Prefs = {
  liked_pieces: number;
  analysed_pieces: number;
  preferences: { category: string; label: string; liked_pieces: number; share_of_liked: number; lift: number }[];
  evidence: string;
  note: string;
};

function PreferencesTab({ meta }: { meta: Meta }) {
  const { operators, operator } = useOperator();
  const [person, setPerson] = useState(operator);
  const p = useData(() => get<Prefs>("/dna/preferences", { person: person || undefined }), [person]);
  const cat = Object.fromEntries(meta.distributions.map((d) => [d.key, d.label]));
  return (
    <Card title="What the liked work has in common">
      <div className="mb-2 flex items-center gap-2 text-xs">
        <select className={cx(input, "text-xs")} value={person} onChange={(e) => setPerson(e.target.value)} aria-label="Person">
          <option value="">everyone</option>
          {operators.map((o) => (
            <option key={o} value={o}>
              {o}
            </option>
          ))}
        </select>
      </div>
      <ErrorBox error={p.error} />
      {p.data && (
        <div className="text-xs" data-testid="dna-preferences">
          <p className="text-mute">
            From {p.data.liked_pieces} liked pieces out of {p.data.analysed_pieces} analysed · evidence: {p.data.evidence}
          </p>
          {p.data.preferences.length === 0 ? (
            <p className="mt-2">No clear pattern yet. Favourites, ratings of 4 or 5, saved styles and adjusted DNA all count once the pieces are analysed.</p>
          ) : (
            <ul className="mt-2 space-y-0.5">
              {p.data.preferences.map((r) => (
                <li key={`${r.category}:${r.label}`}>
                  <span className="text-text">{r.label}</span> <span className="text-mute">({cat[r.category] ?? r.category})</span> · in {r.share_of_liked}% of liked pieces · {r.lift}× as common as overall
                </li>
              ))}
            </ul>
          )}
          <p className="mt-2 text-[11px] text-mute">{p.data.note}</p>
        </div>
      )}
    </Card>
  );
}

function DnaPage() {
  const params = useSearchParams();
  const router = useRouter();
  const meta = useMeta();
  const tab = (params.get("tab") as Tab) || "search";
  const first = params.get("a");
  return (
    <>
      <PageHeader
        title="Artwork DNA"
        intro="Each analysed artwork has a creative profile read from the finished image: influences, textures, linework, palette, typography and more. Search it, compare pieces, blend them, and reuse a look for new work."
      />
      <div className="mb-4 flex flex-wrap gap-1" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => router.replace(`/dna?tab=${t.key}${first ? `&a=${first}` : ""}`)}
            className={cx("rounded-md px-3 py-1.5 text-sm", tab === t.key ? "btn-gold font-semibold" : "border border-line bg-coal hover:border-gold/60")}
          >
            {t.label}
          </button>
        ))}
      </div>
      <ErrorBox error={meta.error} />
      {!meta.data ? (
        <Loading />
      ) : tab === "compare" ? (
        <CompareTab meta={meta.data} first={first} />
      ) : tab === "blend" ? (
        <BlendTab meta={meta.data} first={first} />
      ) : tab === "saved" ? (
        <SavedTab meta={meta.data} />
      ) : tab === "preferences" ? (
        <PreferencesTab meta={meta.data} />
      ) : (
        <SearchTab meta={meta.data} />
      )}
    </>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <DnaPage />
    </Suspense>
  );
}
