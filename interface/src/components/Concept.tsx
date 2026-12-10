"use client";

import Link from "next/link";
import { useState } from "react";
import { assetUrl, get, send, type BrandSummary, type DevelopmentPaths, type ItemRef, type ProjectDetail, type ProjectSummary, type SubjectProfile } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { ProfileCard } from "@/components/Profile";
import { Badge, Button, Card, ErrorBox, cx, input, when } from "@/components/ui";

/** Contextual actions, each opening the Generation Control Center already set up. */
export const CONCEPT_ACTIONS: { action: string; label: string }[] = [
  { action: "related_artwork", label: "Generate related artwork" },
  { action: "related_ideas", label: "Generate related ideas" },
  { action: "similar_designs", label: "Similar designs" },
  { action: "alternative_directions", label: "Alternative interpretations" },
  { action: "complementary", label: "Complementary designs" },
  { action: "develop_collection", label: "Develop into a collection" },
  { action: "apparel_collection", label: "Clothing + headwear collection" },
  { action: "product_line", label: "Develop into a product line" },
  { action: "develop_brand", label: "Develop into a brand" },
  { action: "commercial_opportunities", label: "Explore commercial opportunities" },
];

/** Generation takes at most this many direct references; larger selections go through a project. */
export const MAX_REFERENCES = 12;

export function generateHref(items: ItemRef[], action?: string, extra?: Record<string, string>) {
  const q = new URLSearchParams();
  for (const it of items.slice(0, MAX_REFERENCES)) q.append(it.kind, it.id);
  if (items.length > 1) q.set("source", "0");
  if (action) q.set("action", action);
  for (const [k, v] of Object.entries(extra ?? {})) q.set(k, v);
  return `/generate?${q}`;
}

/** Create a project from items, or add them to an existing one. */
export function ProjectActions({ items, defaultName, onDone, selection }: { items: ItemRef[]; defaultName?: string; onDone?: () => void; selection?: boolean }) {
  const { operator } = useOperator();
  const projects = useData(() => get<ProjectSummary[]>("/projects"), []);
  const act = useAction();
  const [name, setName] = useState(defaultName ?? "");
  const [target, setTarget] = useState("");
  const [made, setMade] = useState<{ id: string; name: string } | null>(null);
  const body = items.map((i) => ({ kind: i.kind, id: i.id }));
  return (
    <div className="space-y-2 text-xs">
      <ErrorBox error={act.error} />
      <div className="flex flex-wrap items-center gap-2">
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="New project name" maxLength={120} className={`${input} w-48`} aria-label="New project name" />
        <Button
          small
          tone="gold"
          disabled={!operator || act.busy || name.trim().length < 2 || items.length === 0}
          onClick={() =>
            act.run(async () => {
              const p = await send<ProjectDetail>("POST", "/projects", { actor: operator, name, items: body });
              setMade({ id: p.id, name: p.name });
              await projects.reload();
              onDone?.();
            })
          }
        >
          {selection ? "Create project from selection" : "Create a creative project"}
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <select value={target} onChange={(e) => setTarget(e.target.value)} className={input} aria-label="Existing project">
          <option value="">Add to an existing project…</option>
          {projects.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        <Button
          small
          disabled={!operator || act.busy || !target || items.length === 0}
          onClick={() =>
            act.run(async () => {
              const p = await send<ProjectDetail>("POST", `/projects/${target}/members`, { actor: operator, items: body });
              setMade({ id: p.id, name: p.name });
              onDone?.();
            })
          }
        >
          Add to project
        </Button>
      </div>
      {made && (
        <p className="text-ok">
          Saved in{" "}
          <Link href={`/projects?id=${made.id}`} className="text-gold hover:underline">
            {made.name}
          </Link>
          .
        </p>
      )}
    </div>
  );
}

/** Floating bar for a multi-selection in a library. */
export function SelectionBar({ items, clear }: { items: ItemRef[]; clear: () => void }) {
  const [open, setOpen] = useState(false);
  if (items.length === 0) return null;
  const actions = [
    { action: "similar_designs", label: "Generate similar artwork" },
    { action: "related_ideas", label: "Generate related ideas" },
    { action: "combine", label: "Combine selected inspirations" },
    { action: "develop_collection", label: "Develop collection" },
    { action: "develop_brand", label: "Develop brand" },
  ];
  return (
    <div className="sticky bottom-2 z-20 mt-3 rounded-lg border border-gold/60 bg-panel/95 p-3 shadow-lg backdrop-blur" data-testid="selection-bar">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge tone="gold">{items.length} selected</Badge>
        {items.length > MAX_REFERENCES ? (
          <span className="text-xs text-warn">
            Generation uses at most {MAX_REFERENCES} references: put a larger selection in a project, then generate from the project.
          </span>
        ) : (
          actions.map((a) => (
            <Link key={a.action} href={generateHref(items, a.action)} className="rounded border border-line px-2 py-1 text-xs hover:border-gold/60">
              {a.label}
            </Link>
          ))
        )}
        <Button small onClick={() => setOpen(!open)}>
          {open ? "Hide project options" : "Projects…"}
        </Button>
        <Button small tone="ghost" onClick={clear}>
          Clear
        </Button>
      </div>
      {open && (
        <div className="mt-2">
          <ProjectActions items={items} selection />
        </div>
      )}
    </div>
  );
}

function PathList({ title, items }: { title: string; items: DevelopmentPaths["brands"] }) {
  if (items.length === 0) return null;
  const href = (k: string, id: string) =>
    k === "brand" ? `/brands?id=${id}` : k === "project" ? `/projects?id=${id}` : k === "run" ? `/generate?run=${id}` : k === "artwork" ? `/artwork?id=${id}` : `/artwork`;
  return (
    <div>
      <div className="text-[11px] uppercase tracking-[0.14em] text-mute">{title}</div>
      <ul className="mt-1 space-y-1">
        {items.map((p) => (
          <li key={`${p.kind}-${p.id}`} className="flex items-center gap-2">
            {p.thumbnail_asset_id && <img src={assetUrl(p.thumbnail_asset_id)} alt="" className="art-surface h-8 w-8 rounded object-cover" loading="lazy" />}
            <Link href={href(p.kind, p.id)} className="text-gold hover:underline">
              {p.title}
            </Link>
            <span className="text-mute">
              {p.relation.replaceAll("_", " ")}
              {p.detail ? ` · ${p.detail}` : ""} · {when(p.created_at)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Add an artwork or idea to an existing brand (its source is never changed). */
function AddToBrand({ item }: { item: ItemRef }) {
  const { operator } = useOperator();
  const brands = useData(() => get<BrandSummary[]>("/brands"), []);
  const act = useAction();
  const [brand, setBrand] = useState("");
  const [done, setDone] = useState(false);
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <select value={brand} onChange={(e) => setBrand(e.target.value)} className={input} aria-label="Brand">
        <option value="">Add to an existing brand…</option>
        {brands.data?.map((b) => (
          <option key={b.id} value={b.id}>
            {b.name}
          </option>
        ))}
      </select>
      <Button
        small
        disabled={!operator || act.busy || !brand}
        onClick={() =>
          act.run(async () => {
            await send("POST", `/brands/${brand}/sources`, { actor: operator, kind: item.kind, id: item.id });
            setDone(true);
          })
        }
      >
        Add to brand
      </Button>
      {done && (
        <Link href={`/brands?id=${brand}`} className="text-ok hover:underline">
          Added: open the brand
        </Link>
      )}
      <ErrorBox error={act.error} />
    </div>
  );
}

/**
 * Concept expansion for one artwork or idea: contextual actions, its concept profile, and
 * every path it has been developed along (brands, projects, runs, derived work) so they can
 * be compared before committing. The source itself is never changed.
 */
export function ConceptPanel({ item, title }: { item: ItemRef; title: string }) {
  const paths = useData(() => get<DevelopmentPaths>(`/development/${item.kind}/${item.id}`), [item.id]);
  const profile = useData(() => get<SubjectProfile>(`/profiles/${item.kind}/${item.id}`), [item.id]);
  const d = paths.data;
  return (
    <div className="space-y-3" data-testid="concept-panel">
      <Card title="Develop this concept">
        <div className="flex flex-wrap gap-1">
          {CONCEPT_ACTIONS.map((a) => (
            <Link key={a.action} href={generateHref([item], a.action)} className={cx("rounded border px-2 py-1 text-xs hover:border-gold/60", a.action === "develop_brand" ? "border-gold/60 text-gold" : "border-line")}>
              {a.label}
            </Link>
          ))}
        </div>
        <div className="mt-3 space-y-2 border-t border-line/50 pt-2">
          <ProjectActions items={[item]} defaultName={title} onDone={() => void paths.reload()} />
          <AddToBrand item={item} />
        </div>
      </Card>
      {profile.data && (
        <ProfileCard
          kind={item.kind}
          id={item.id}
          profile={profile.data.profile}
          versions={profile.data.versions}
          onChanged={() => {
            void profile.reload();
            void paths.reload();
          }}
        />
      )}
      <Card title="Development paths">
        <ErrorBox error={paths.error} />
        {d && (
          <div className="space-y-3 text-xs" data-testid="development-paths">
            <div>
              {d.unchanged ? <Badge tone="ok">source unchanged</Badge> : <Badge tone="bad">source file differs from its record</Badge>}
            </div>
            <PathList title="Brands" items={d.brands} />
            <PathList title="Projects" items={d.projects} />
            <PathList title="Generation runs" items={d.runs} />
            <PathList title="Derived work" items={d.derived} />
            {d.brands.length + d.projects.length + d.runs.length + d.derived.length === 0 && <p className="text-mute">Not developed yet.</p>}
          </div>
        )}
      </Card>
    </div>
  );
}
