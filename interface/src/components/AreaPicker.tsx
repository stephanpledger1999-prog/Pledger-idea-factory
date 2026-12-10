"use client";

import { useMemo, useState } from "react";
import type { AreaView } from "@/lib/api";
import { Badge, Button, cx, input } from "@/components/ui";

export type TriState = "include" | "exclude";
export type Picks = Record<string, TriState>;
/** Exclusions that reach an area from somewhere else (a parent, a global rule, a project). */
export type Inherited = Record<string, { via: string; scope: string; strength: string }[]>;

const NEXT: Record<string, TriState | null> = { none: "include", include: "exclude", exclude: null };

export function useTree(areas: AreaView[]) {
  return useMemo(() => {
    const bySlug = new Map(areas.map((a) => [a.slug, a]));
    const byId = new Map(areas.map((a) => [a.id, a]));
    const children = new Map<string | null, AreaView[]>();
    for (const a of areas) {
      const parent = a.parent_id && byId.has(a.parent_id) ? a.parent_id : null;
      children.set(parent, [...(children.get(parent) ?? []), a]);
    }
    for (const list of children.values()) list.sort((x, y) => x.name.localeCompare(y.name));
    const ancestors = (a: AreaView): AreaView[] => {
      const out: AreaView[] = [];
      let cur = a.parent_id ? byId.get(a.parent_id) : undefined;
      while (cur) {
        out.push(cur);
        cur = cur.parent_id ? byId.get(cur.parent_id) : undefined;
      }
      return out;
    };
    return { bySlug, byId, children, ancestors };
  }, [areas]);
}

/** Exclusions inherited inside the current picks: an excluded parent excludes its children. */
export function localInherited(areas: AreaView[], picks: Picks, tree: ReturnType<typeof useTree>): Inherited {
  const out: Inherited = {};
  for (const a of areas) {
    for (const anc of tree.ancestors(a)) {
      if (picks[anc.slug] === "exclude") (out[a.slug] ??= []).push({ via: anc.slug, scope: "this selection", strength: "strict" });
    }
  }
  return out;
}

function StateButton({ state, onClick, name }: { state: TriState | "none"; onClick: () => void; name: string }) {
  const label = state === "include" ? "Included" : state === "exclude" ? "Excluded" : "Neutral";
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`${name}: ${label}`}
      data-state={state}
      title="Click to cycle: neutral, included, excluded"
      className={cx(
        "w-20 shrink-0 rounded border px-1 py-0.5 text-[11px]",
        state === "include" && "border-ok/60 bg-ok/10 text-ok",
        state === "exclude" && "border-bad/60 bg-bad/10 text-bad",
        state === "none" && "border-line text-mute hover:border-gold/50",
      )}
    >
      {state === "include" ? "✓ include" : state === "exclude" ? "✕ exclude" : "neutral"}
    </button>
  );
}

/**
 * Searchable, expandable creative-area hierarchy with three states per area. Excluding a
 * parent excludes everything under it, including areas the factory discovers later; the
 * inherited exclusions and any that come from global, project, mode or brand rules are shown.
 */
export function AreaPicker({
  areas,
  picks,
  onChange,
  inherited = {},
  height = "max-h-80",
  allowInclude = true,
}: {
  areas: AreaView[];
  picks: Picks;
  onChange: (next: Picks) => void;
  inherited?: Inherited;
  height?: string;
  allowInclude?: boolean;
}) {
  const tree = useTree(areas);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const local = localInherited(areas, picks, tree);
  const all: Inherited = { ...inherited };
  for (const [k, v] of Object.entries(local)) all[k] = [...(all[k] ?? []), ...v];

  const query = q.trim().toLowerCase();
  const matches = useMemo(() => {
    if (!query) return null;
    const hit = new Set<string>();
    for (const a of areas) {
      if (a.name.toLowerCase().includes(query) || a.slug.includes(query) || a.synonyms.some((s) => s.toLowerCase().includes(query))) {
        hit.add(a.id);
        for (const anc of tree.ancestors(a)) hit.add(anc.id);
      }
    }
    return hit;
  }, [query, areas, tree]);

  const set = (slug: string, state: TriState | null) => {
    const next = { ...picks };
    if (state === null || (state === "include" && !allowInclude)) delete next[slug];
    else next[slug] = state;
    onChange(next);
  };
  const cycle = (slug: string) => {
    const cur = picks[slug] ?? "none";
    let nxt: TriState | null = NEXT[cur] ?? null;
    if (nxt === "include" && !allowInclude) nxt = "exclude";
    set(slug, nxt);
  };
  const roots = tree.children.get(null) ?? [];
  const bulk = (state: TriState | null) => {
    if (state === null) return onChange({});
    const next: Picks = { ...picks };
    for (const r of roots) next[r.slug] = state;
    onChange(next);
  };

  const row = (a: AreaView, depth: number) => {
    if (matches && !matches.has(a.id)) return null;
    const kids = tree.children.get(a.id) ?? [];
    const expanded = open[a.id] ?? Boolean(matches);
    const state = picks[a.slug] ?? "none";
    const inh = all[a.slug];
    const viaNames = inh?.map((i) => `${tree.bySlug.get(i.via)?.name ?? i.via} (${i.scope}, ${i.strength})`);
    const conflict = state === "include" && inh && inh.length > 0;
    return (
      <li key={a.id}>
        <div className="flex items-center gap-2 py-0.5" style={{ paddingLeft: depth * 14 }}>
          {kids.length > 0 ? (
            <button type="button" className="w-4 text-xs text-mute hover:text-gold" onClick={() => setOpen({ ...open, [a.id]: !expanded })} aria-label={expanded ? "Collapse" : "Expand"}>
              {expanded ? "▾" : "▸"}
            </button>
          ) : (
            <span className="w-4" />
          )}
          <StateButton state={state} onClick={() => cycle(a.slug)} name={a.name} />
          <span className={cx("text-sm", state === "exclude" || (inh && state !== "include") ? "text-mute line-through decoration-bad/60" : "text-text")}>{a.name}</span>
          {a.origin !== "seed" && <Badge tone={a.origin === "discovered" ? "gold" : "plain"}>{a.origin}</Badge>}
          {a.kind !== "area" && a.kind !== "category" && <span className="text-[10px] text-mute">{a.kind.replaceAll("_", " ")}</span>}
          {inh && inh.length > 0 && state !== "exclude" && (
            <span className={cx("text-[11px]", conflict ? "text-bad" : "text-warn")} title={viaNames?.join("; ")}>
              {conflict ? "⚠ conflict: excluded via " : "excluded via "}
              {viaNames?.[0]}
              {viaNames && viaNames.length > 1 ? ` +${viaNames.length - 1}` : ""}
            </span>
          )}
        </div>
        {expanded && kids.length > 0 && <ul>{kids.map((k) => row(k, depth + 1))}</ul>}
      </li>
    );
  };

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search areas, styles, subjects…" className={`${input} w-56`} aria-label="Search areas" />
        {allowInclude && (
          <Button small onClick={() => bulk("include")}>
            Include all
          </Button>
        )}
        <Button small onClick={() => bulk("exclude")}>
          Exclude all
        </Button>
        <Button small tone="ghost" onClick={() => bulk(null)}>
          Clear
        </Button>
      </div>
      <ul className={cx("overflow-auto rounded-md border border-line bg-ink/40 p-2", height)} data-testid="area-tree">
        {roots.map((r) => row(r, 0))}
      </ul>
    </div>
  );
}

/** One-line summary of picks: "Including 2 · Excluding Horror, Children's apparel". */
export function PickSummary({ picks, areas }: { picks: Picks; areas: AreaView[] }) {
  const name = (s: string) => areas.find((a) => a.slug === s)?.name ?? s;
  const inc = Object.entries(picks).filter(([, v]) => v === "include").map(([k]) => name(k));
  const exc = Object.entries(picks).filter(([, v]) => v === "exclude").map(([k]) => name(k));
  if (!inc.length && !exc.length) return <span className="text-xs text-mute">No areas chosen: the factory explores on its own.</span>;
  return (
    <span className="text-xs text-mute">
      {inc.length > 0 && (
        <>
          Including <span className="text-ok">{inc.join(", ")}</span>
        </>
      )}
      {inc.length > 0 && exc.length > 0 && " · "}
      {exc.length > 0 && (
        <>
          Excluding <span className="text-bad">{exc.join(", ")}</span>
        </>
      )}
    </span>
  );
}
