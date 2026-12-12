"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { get, send, type S } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, Loading, PageHeader, cx, input, when } from "@/components/ui";

type List = S["KnowledgeList"];
type Item = S["KnowledgeItem"];
type Source = { key: string; title: string; author: string; year: number | null; publisher: string; kind: string; url: string | null; url_checked_on: string | null; locator: string };
type LinkRow = { direction: "in" | "out"; key: string; kind: string; label: string; note: string; name: string; entry_kind: string; status: string };
type Detail = {
  key: string;
  kind: string;
  kind_label: string;
  name: string;
  summary: string;
  why_it_works: string;
  how_to_use: string;
  when_to_break: string;
  failure_modes: string;
  visual_signals: string[];
  vocabulary: string[];
  suits: string[];
  status: string;
  origin: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  updated_by: string;
  updated_at: string;
  provenance: string;
  sources: Source[];
  links: LinkRow[];
  uses: Record<string, { times: number; artworks: number }>;
  kept_artworks: number;
};

const STAGES: Record<string, string> = { study: "studies", concept: "concepts", direction: "art direction", critique: "critiques", refinement: "fixes" };
const TEXT_FIELDS: [keyof Detail, string][] = [
  ["summary", "What it is"],
  ["why_it_works", "Why it works"],
  ["how_to_use", "How to use it"],
  ["when_to_break", "When breaking it works"],
  ["failure_modes", "How it fails"],
];

function EntryForm({ initial, kinds, onSaved, onCancel }: { initial?: Detail; kinds: Record<string, string>; onSaved: (d: Detail) => void; onCancel: () => void }) {
  const { operator } = useOperator();
  const act = useAction();
  const [f, setF] = useState({
    kind: initial?.kind ?? "principle",
    name: initial?.name ?? "",
    summary: initial?.summary ?? "",
    why_it_works: initial?.why_it_works ?? "",
    how_to_use: initial?.how_to_use ?? "",
    when_to_break: initial?.when_to_break ?? "",
    failure_modes: initial?.failure_modes ?? "",
    visual_signals: (initial?.visual_signals ?? []).join("; "),
    vocabulary: (initial?.vocabulary ?? []).join("; "),
  });
  const list = (v: string) => v.split(";").map((x) => x.trim()).filter(Boolean);
  const save = () =>
    act.run(async () => {
      const body = { actor: operator, ...f, visual_signals: list(f.visual_signals), vocabulary: list(f.vocabulary) };
      const d = initial ? await send<Detail>("PUT", `/art-knowledge/${initial.key}`, body) : await send<Detail>("POST", "/art-knowledge", body);
      onSaved(d);
    });
  const field = (k: keyof typeof f, label: string, rows = 2) => (
    <label className="grid gap-1 text-xs">
      <span className="text-mute">{label}</span>
      <textarea className={input} rows={rows} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
    </label>
  );
  return (
    <div className="grid gap-2" data-testid="knowledge-form">
      <ErrorBox error={act.error} />
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="grid gap-1 text-xs">
          <span className="text-mute">Name</span>
          <input className={input} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        </label>
        <label className="grid gap-1 text-xs">
          <span className="text-mute">Kind</span>
          <select className={input} value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
            {Object.entries(kinds).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </select>
        </label>
      </div>
      {field("summary", "What it is (one or two sentences)")}
      {field("why_it_works", "Why it works (the reason, not a definition)", 3)}
      {field("how_to_use", "How to use it")}
      {field("when_to_break", "When breaking it works")}
      {field("failure_modes", "How it fails")}
      {field("visual_signals", "What to look for in an image (separate with ;)", 1)}
      {field("vocabulary", "Words people use for it (separate with ;)", 1)}
      <div className="flex gap-2">
        <Button tone="gold" disabled={act.busy || !operator} onClick={() => void save()}>
          {initial ? "Save changes" : "Add to the library"}
        </Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
      {!operator && <p className="text-xs text-mute">Pick your name first.</p>}
    </div>
  );
}

function EntryDetail({ id, kinds, linkKinds, onChanged }: { id: string; kinds: Record<string, string>; linkKinds: Record<string, string>; onChanged: () => void }) {
  const { operator } = useOperator();
  const d = useData(() => get<Detail>(`/art-knowledge/${id}`), [id]);
  const act = useAction();
  const [editing, setEditing] = useState(false);
  const [src, setSrc] = useState({ title: "", author: "", year: "", url: "", locator: "", kind: "book" });
  const [rel, setRel] = useState({ to: "", kind: "related", note: "" });
  if (d.loading) return <Loading />;
  if (!d.data) return <ErrorBox error={d.error} />;
  const e = d.data;
  const post = (path: string, body: Record<string, unknown>) =>
    act.run(async () => {
      d.setData(await send<Detail>("POST", `/art-knowledge/${e.key}${path}`, { actor: operator, ...body }));
      onChanged();
    });
  if (editing)
    return (
      <EntryForm
        initial={e}
        kinds={kinds}
        onCancel={() => setEditing(false)}
        onSaved={(n) => {
          d.setData(n);
          setEditing(false);
          onChanged();
        }}
      />
    );
  const used = Object.entries(e.uses);
  return (
    <div className="space-y-3 text-sm" data-testid="knowledge-detail">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-lg text-text">{e.name}</h2>
          <Badge>{e.kind_label}</Badge>
          {e.status === "proposed" && <Badge tone="gold">proposed</Badge>}
          {e.status === "retired" && <Badge tone="warn">retired</Badge>}
        </div>
        <p className={cx("mt-1 text-xs", e.reviewed_by ? "text-ok" : "text-mute")}>{e.provenance}</p>
      </div>
      <ErrorBox error={act.error} />
      {TEXT_FIELDS.map(([k, label]) =>
        e[k] ? (
          <div key={k}>
            <div className="text-[11px] uppercase tracking-[0.12em] text-mute">{label}</div>
            <p>{String(e[k])}</p>
          </div>
        ) : null,
      )}
      {e.visual_signals.length > 0 && <p className="text-xs text-mute">Look for: {e.visual_signals.join("; ")}</p>}
      {e.vocabulary.length > 0 && <p className="text-xs text-mute">Also called: {e.vocabulary.join("; ")}</p>}
      {e.suits.length > 0 && <p className="text-xs text-mute">Suits: {e.suits.join("; ")}</p>}

      <div>
        <div className="text-[11px] uppercase tracking-[0.12em] text-mute">Sources</div>
        {e.sources.length === 0 ? (
          <p className="text-xs text-mute">No source yet: this is Claude&apos;s studio knowledge or a person&apos;s observation until one is added.</p>
        ) : (
          <ul className="list-disc pl-4 text-xs">
            {e.sources.map((s) => (
              <li key={s.key}>
                {s.author ? `${s.author}, ` : ""}
                {s.url ? (
                  <a href={s.url} target="_blank" rel="noreferrer" className="text-gold hover:underline">
                    {s.title}
                  </a>
                ) : (
                  <i>{s.title}</i>
                )}
                {s.year ? ` (${s.year})` : ""}
                {s.publisher ? `, ${s.publisher}` : ""}
                {s.locator ? `, ${s.locator}` : ""}
                {s.url_checked_on ? <span className="text-mute"> · link checked {s.url_checked_on}</span> : null}
              </li>
            ))}
          </ul>
        )}
      </div>

      {e.links.length > 0 && (
        <div>
          <div className="text-[11px] uppercase tracking-[0.12em] text-mute">Related knowledge</div>
          <ul className="text-xs">
            {e.links.map((l, i) => (
              <li key={i}>
                {l.direction === "out" ? (
                  <>
                    {l.label}{" "}
                    <Link href={`/knowledge?key=${l.key}`} className="text-gold hover:underline">
                      {l.name}
                    </Link>
                  </>
                ) : (
                  <>
                    <Link href={`/knowledge?key=${l.key}`} className="text-gold hover:underline">
                      {l.name}
                    </Link>{" "}
                    {l.label} this
                  </>
                )}
                {l.note ? <span className="text-mute"> ({l.note})</span> : null}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="text-xs text-mute">
        {used.length === 0
          ? "Not used by the pipeline yet."
          : `Used in ${used.map(([s, u]) => `${u.times} ${STAGES[s] ?? s}`).join(", ")}; ${e.kept_artworks} kept or favourite piece${e.kept_artworks === 1 ? "" : "s"} built on it.`}{" "}
        Last changed by {e.updated_by} {when(e.updated_at)}.
      </div>

      {operator && (
        <div className="flex flex-wrap gap-2">
          {e.status === "proposed" && (
            <Button tone="gold" disabled={act.busy} onClick={() => void post("/status", { status: "active" })}>
              Accept: the pipeline may use it
            </Button>
          )}
          {e.status !== "proposed" && !e.reviewed_by && (
            <Button disabled={act.busy} onClick={() => void post("/review", {})}>
              I checked it against its sources
            </Button>
          )}
          <Button disabled={act.busy} onClick={() => setEditing(true)}>
            Edit
          </Button>
          {e.status === "retired" ? (
            <Button disabled={act.busy} onClick={() => void post("/status", { status: "active" })}>
              Bring back
            </Button>
          ) : (
            <Button disabled={act.busy} onClick={() => void post("/status", { status: "retired" })}>
              {e.status === "proposed" ? "Reject" : "Retire"}
            </Button>
          )}
        </div>
      )}

      {operator && (
        <details className="rounded-md border border-line p-2 text-xs">
          <summary className="cursor-pointer text-gold">Add a source or a relation</summary>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            <div className="grid gap-1">
              <span className="text-mute">Source</span>
              <select className={input} value={src.kind} onChange={(x) => setSrc({ ...src, kind: x.target.value })}>
                {["book", "article", "museum", "reference", "person", "observation"].map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
              <input className={input} placeholder="Title" value={src.title} onChange={(x) => setSrc({ ...src, title: x.target.value })} />
              <input className={input} placeholder="Author" value={src.author} onChange={(x) => setSrc({ ...src, author: x.target.value })} />
              <input className={input} placeholder="Year" value={src.year} onChange={(x) => setSrc({ ...src, year: x.target.value })} />
              <input className={input} placeholder="Link (https://…)" value={src.url} onChange={(x) => setSrc({ ...src, url: x.target.value })} />
              <input className={input} placeholder="Chapter or page" value={src.locator} onChange={(x) => setSrc({ ...src, locator: x.target.value })} />
              <Button
                disabled={act.busy || !src.title.trim()}
                onClick={() => void post("/sources", { ...src, year: src.year ? Number(src.year) : null }).then((ok) => ok && setSrc({ title: "", author: "", year: "", url: "", locator: "", kind: "book" }))}
              >
                Cite it
              </Button>
            </div>
            <div className="grid content-start gap-1">
              <span className="text-mute">Relation</span>
              <select className={input} value={rel.kind} onChange={(x) => setRel({ ...rel, kind: x.target.value })}>
                {Object.entries(linkKinds).map(([k, l]) => (
                  <option key={k} value={k}>
                    this {l}
                  </option>
                ))}
              </select>
              <input className={input} placeholder="key of the other entry, e.g. negative_space" value={rel.to} onChange={(x) => setRel({ ...rel, to: x.target.value.trim() })} />
              <input className={input} placeholder="Why (optional)" value={rel.note} onChange={(x) => setRel({ ...rel, note: x.target.value })} />
              <Button disabled={act.busy || !rel.to} onClick={() => void post("/links", rel).then((ok) => ok && setRel({ to: "", kind: "related", note: "" }))}>
                Relate
              </Button>
            </div>
          </div>
        </details>
      )}
    </div>
  );
}

function Page() {
  const params = useSearchParams();
  const router = useRouter();
  const key = params.get("key");
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const list = useData(() => get<List>("/art-knowledge", { kind: kind || undefined, status: status || undefined, q: q || undefined }), [kind, status, q]);
  const open = (k: string) => router.push(`/knowledge?key=${k}`);
  const data = list.data;
  const groups = new Map<string, Item[]>();
  for (const i of data?.items ?? []) groups.set(i.kind_label, [...(groups.get(i.kind_label) ?? []), i]);
  return (
    <div>
      <PageHeader
        title="Art knowledge"
        intro="The principles, techniques, movements and pitfalls the creative pipeline reasons with, each with why it works, when breaking it works and where it comes from. Add what you know; accept or reject what the pipeline proposes."
        actions={
          <Button tone="gold" onClick={() => setAdding(true)}>
            Add an entry
          </Button>
        }
      />
      {data && data.proposed > 0 && status !== "proposed" && (
        <button type="button" className="mb-3 text-sm text-gold hover:underline" onClick={() => setStatus("proposed")}>
          {data.proposed} proposed by the pipeline wait for you
        </button>
      )}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <Card>
          <div className="mb-2 flex flex-wrap gap-2">
            <input className={cx(input, "flex-1")} placeholder="Search: contrast, hatching, kintsugi…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search knowledge" />
            <select className={input} value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Kind">
              <option value="">All kinds</option>
              {Object.entries(data?.kinds ?? {}).map(([k, l]) => (
                <option key={k} value={k}>
                  {l} {data?.counts[k] ? `(${data.counts[k]})` : ""}
                </option>
              ))}
            </select>
            <select className={input} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
              <option value="">In use</option>
              <option value="proposed">Proposed</option>
              <option value="retired">Retired</option>
            </select>
          </div>
          {list.loading && !data ? (
            <Loading />
          ) : (data?.items.length ?? 0) === 0 ? (
            <Empty>Nothing matches.</Empty>
          ) : (
            <div className="max-h-[70vh] space-y-3 overflow-y-auto pr-1">
              {[...groups.entries()].map(([label, items]) => (
                <div key={label}>
                  <div className="text-[11px] uppercase tracking-[0.12em] text-mute">{label}</div>
                  {items.map((i) => (
                    <button
                      key={i.key}
                      type="button"
                      onClick={() => open(i.key)}
                      className={cx("block w-full rounded px-2 py-1 text-left text-sm hover:bg-coal", key === i.key && "bg-coal text-gold")}
                    >
                      <span>{i.name}</span>
                      {i.reviewed && <span className="ml-1 text-[10px] text-ok">reviewed</span>}
                      {i.uses > 0 && <span className="ml-1 text-[10px] text-mute">used {i.uses}×</span>}
                      <div className="truncate text-xs text-mute">{i.summary}</div>
                    </button>
                  ))}
                </div>
              ))}
            </div>
          )}
          {data && <p className="mt-2 text-[11px] text-mute">{data.note}</p>}
        </Card>
        <Card>
          {adding ? (
            <EntryForm
              kinds={data?.kinds ?? {}}
              onCancel={() => setAdding(false)}
              onSaved={(d) => {
                setAdding(false);
                void list.reload();
                open(d.key);
              }}
            />
          ) : key ? (
            <EntryDetail id={key} kinds={data?.kinds ?? {}} linkKinds={data?.link_kinds ?? {}} onChanged={() => void list.reload()} />
          ) : (
            <p className="text-sm text-mute">Pick an entry to see why it works, where it comes from, how it relates to others and which pieces were built on it.</p>
          )}
        </Card>
      </div>
    </div>
  );
}

export default function KnowledgePage() {
  return (
    <Suspense fallback={<Loading />}>
      <Page />
    </Suspense>
  );
}
