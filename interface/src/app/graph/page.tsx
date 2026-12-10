"use client";

import Link from "next/link";
import { Suspense, useEffect, useMemo, useRef, useState, type PointerEvent, type WheelEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { get, type IdeaGraph, type GraphNode, type Themes } from "@/lib/api";
import { useData } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, LAYER_LABEL, Loading, PageHeader, input } from "@/components/ui";

const W = 1000;
const H = 700;

/** Category colours: distinct on the dark background; ideas without a category are grey. */
const PALETTE = ["#c9a24a", "#5fa8d3", "#8bc34a", "#e57373", "#ba68c8", "#4db6ac", "#ffb74d", "#9575cd", "#f06292", "#aed581", "#4fc3f7", "#dce775"];
const NO_THEME = "#6b6a66";

const LINK_STYLE: Record<string, { color: string; dash?: string; label: string }> = {
  duplicate_of: { color: "#e57373", dash: "4 3", label: "Duplicate of" },
  variant_of: { color: "#c9a24a", label: "Variant of" },
  similar_to: { color: "#8d8a83", label: "Similar to" },
  complements: { color: "#8bc34a", label: "Complements" },
  derived_from: { color: "#5fa8d3", label: "Derived from" },
  contradicts: { color: "#ffb74d", label: "Contradicts" },
  same_structure: { color: "#ba68c8", dash: "1 3", label: "Same structure" },
};

/** How a one-way link reads from the idea it points at. */
const INCOMING_LABEL: Record<string, string> = {
  duplicate_of: "Has duplicate",
  variant_of: "Has variant",
  derived_from: "Source of",
};

type Point = { x: number; y: number };

/** A small force layout: ideas repel, links pull, each category pulls towards its own spot. */
function layout(g: IdeaGraph, themeIndex: Map<string, number>): Map<string, Point> {
  const n = g.nodes.length;
  const groups = Math.max(1, themeIndex.size + 1);
  const px = new Float64Array(n);
  const py = new Float64Array(n);
  const ax = new Float64Array(n);
  const ay = new Float64Array(n);
  g.nodes.forEach((node, i) => {
    const t = node.theme_id ? (themeIndex.get(node.theme_id) ?? 0) : themeIndex.size;
    const angle = (2 * Math.PI * t) / groups;
    const r = 220 + ((i * 37) % 90);
    px[i] = W / 2 + Math.cos(angle + (i % 7) * 0.05) * r;
    py[i] = H / 2 + Math.sin(angle + (i % 7) * 0.05) * r * 0.7;
    ax[i] = W / 2 + Math.cos(angle) * 320;
    ay[i] = H / 2 + Math.sin(angle) * 230;
  });
  const index = new Map(g.nodes.map((node, i) => [node.id, i]));
  const links: [number, number][] = [];
  for (const e of g.edges) {
    const a = index.get(e.source);
    const b = index.get(e.target);
    if (a !== undefined && b !== undefined) links.push([a, b]);
  }
  const k = Math.sqrt((W * H) / Math.max(1, n)) * 0.35;
  const reach = 9 * k * k; // ideas further apart than 3k no longer push each other
  const steps = n > 400 ? 120 : 200;
  const dx = new Float64Array(n);
  const dy = new Float64Array(n);
  const at = (arr: Float64Array, i: number) => arr[i] ?? 0;
  for (let step = 0; step < steps; step++) {
    const heat = 1 - step / steps;
    dx.fill(0);
    dy.fill(0);
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        let x = at(px, i) - at(px, j);
        let y = at(py, i) - at(py, j);
        let d2 = x * x + y * y;
        if (d2 > reach) continue;
        if (d2 < 0.01) {
          x = (i - j) * 0.1;
          y = 0.1;
          d2 = x * x + y * y;
        }
        const f = (k * k) / d2;
        dx[i] = at(dx, i) + x * f;
        dy[i] = at(dy, i) + y * f;
        dx[j] = at(dx, j) - x * f;
        dy[j] = at(dy, j) - y * f;
      }
    }
    for (const [a, b] of links) {
      const x = at(px, a) - at(px, b);
      const y = at(py, a) - at(py, b);
      const f = (Math.sqrt(x * x + y * y) || 0.1) / k;
      dx[a] = at(dx, a) - x * f;
      dy[a] = at(dy, a) - y * f;
      dx[b] = at(dx, b) + x * f;
      dy[b] = at(dy, b) + y * f;
    }
    for (let i = 0; i < n; i++) {
      const fx = at(dx, i) + (at(ax, i) - at(px, i)) * 0.6;
      const fy = at(dy, i) + (at(ay, i) - at(py, i)) * 0.6;
      const len = Math.sqrt(fx * fx + fy * fy) || 1;
      const move = Math.min(len, 30 * heat + 1);
      px[i] = Math.min(W - 10, Math.max(10, at(px, i) + (fx / len) * move));
      py[i] = Math.min(H - 10, Math.max(10, at(py, i) + (fy / len) * move));
    }
  }
  return new Map(g.nodes.map((node, i) => [node.id, { x: at(px, i), y: at(py, i) }]));
}

function GraphView() {
  const router = useRouter();
  const focus = useSearchParams().get("focus") ?? undefined;
  const [theme, setTheme] = useState("");
  const [layer, setLayer] = useState("");
  const [structure, setStructure] = useState(false);
  const [limit, setLimit] = useState(250);
  const [selected, setSelected] = useState<string | null>(focus ?? null);
  const [hover, setHover] = useState<string | null>(null);
  const [view, setView] = useState({ x: 0, y: 0, scale: 1 });
  const drag = useRef<{ x: number; y: number } | null>(null);

  const themes = useData(() => get<Themes>("/themes"), []);
  const graph = useData(
    () =>
      get<IdeaGraph>("/graph", {
        focus,
        theme: focus ? undefined : theme || undefined,
        layer: focus ? undefined : layer || undefined,
        structure: structure ? "true" : undefined,
        limit,
      }),
    [focus, theme, layer, structure, limit],
  );
  useEffect(() => {
    setSelected(focus ?? null);
    setView({ x: 0, y: 0, scale: 1 });
  }, [focus]);

  const g = graph.data;
  const themeIndex = useMemo(() => {
    const ids: string[] = [];
    for (const node of g?.nodes ?? []) if (node.theme_id && !ids.includes(node.theme_id)) ids.push(node.theme_id);
    return new Map(ids.map((id, i) => [id, i]));
  }, [g]);
  const pos = useMemo(() => (g ? layout(g, themeIndex) : new Map<string, Point>()), [g, themeIndex]);
  const byId = useMemo(() => new Map((g?.nodes ?? []).map((node) => [node.id, node])), [g]);
  const colour = (node: GraphNode) =>
    node.theme_id ? PALETTE[(themeIndex.get(node.theme_id) ?? 0) % PALETTE.length] : NO_THEME;
  const legend = useMemo(() => {
    const seen = new Map<string, { name: string; count: number }>();
    for (const node of g?.nodes ?? []) {
      const key = node.theme_id ?? "";
      const entry = seen.get(key) ?? { name: node.theme ?? "Not sorted yet", count: 0 };
      entry.count += 1;
      seen.set(key, entry);
    }
    return [...seen.entries()];
  }, [g]);
  const kinds = useMemo(() => [...new Set((g?.edges ?? []).map((e) => e.kind))], [g]);

  const active = hover ?? selected;
  const neighbours = useMemo(() => {
    const s = new Set<string>();
    if (!active || !g) return s;
    for (const e of g.edges) {
      if (e.source === active) s.add(e.target);
      if (e.target === active) s.add(e.source);
    }
    return s;
  }, [active, g]);
  const chosen = selected ? byId.get(selected) : undefined;
  const chosenLinks = (g?.edges ?? []).filter((e) => selected && (e.source === selected || e.target === selected));

  const onWheel = (e: WheelEvent<SVGSVGElement>) => {
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    setView((v) => ({ ...v, scale: Math.min(6, Math.max(0.4, v.scale * factor)) }));
  };
  const onDown = (e: PointerEvent<SVGSVGElement>) => {
    if ((e.target as Element).tagName === "circle") return;
    drag.current = { x: e.clientX, y: e.clientY };
  };
  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    if (!drag.current) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = W / rect.width;
    const dx = (e.clientX - drag.current.x) * ratio;
    const dy = (e.clientY - drag.current.y) * ratio;
    drag.current = { x: e.clientX, y: e.clientY };
    setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy }));
  };

  return (
    <div>
      <PageHeader
        title="Idea Graph"
        intro="Every point is an idea, coloured by its category. Lines show how ideas relate: duplicates, variants, close relatives, and optionally ideas built on the same structure. Click a point to see its links; scroll to zoom and drag to move around."
      />
      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
        {focus ? (
          <>
            <span className="text-mute">Showing one idea and everything up to two links away.</span>
            <Button small onClick={() => router.push("/graph")}>
              Show all ideas
            </Button>
          </>
        ) : (
          <>
            <select value={theme} onChange={(e) => setTheme(e.target.value)} className={input} aria-label="Category">
              <option value="">All categories</option>
              {themes.data?.themes.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
            <select value={layer} onChange={(e) => setLayer(e.target.value)} className={input} aria-label="Stage">
              <option value="">All stages</option>
              {Object.entries(LAYER_LABEL).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <select value={limit} onChange={(e) => setLimit(Number(e.target.value))} className={input} aria-label="How many ideas">
              {[100, 250, 400, 600].map((v) => (
                <option key={v} value={v}>
                  Up to {v} ideas
                </option>
              ))}
            </select>
          </>
        )}
        <label className="flex items-center gap-1.5 text-mute">
          <input type="checkbox" checked={structure} onChange={(e) => setStructure(e.target.checked)} />
          Link ideas with the same structure
        </label>
        <Button small onClick={() => setView({ x: 0, y: 0, scale: 1 })}>
          Reset view
        </Button>
      </div>
      <ErrorBox error={graph.error} />
      {!g ? (
        graph.error ? null : <Loading what="Laying out the graph" />
      ) : g.nodes.length === 0 ? (
        <Empty>No ideas match these filters.</Empty>
      ) : (
        <div className="grid gap-4 xl:grid-cols-4">
          <div className="xl:col-span-3">
            <div className="overflow-hidden rounded-lg border border-line bg-coal">
              <svg
                viewBox={`0 0 ${W} ${H}`}
                className="h-[70vh] w-full cursor-grab touch-none select-none active:cursor-grabbing"
                onWheel={onWheel}
                onPointerDown={onDown}
                onPointerMove={onMove}
                onPointerUp={() => (drag.current = null)}
                onPointerLeave={() => (drag.current = null)}
                role="img"
                aria-label={`Graph of ${g.nodes.length} ideas and ${g.edges.length} links`}
              >
                <g transform={`translate(${view.x + (W / 2) * (1 - view.scale)} ${view.y + (H / 2) * (1 - view.scale)}) scale(${view.scale})`}>
                  {g.edges.map((e) => {
                    const a = pos.get(e.source);
                    const b = pos.get(e.target);
                    if (!a || !b) return null;
                    const style = LINK_STYLE[e.kind] ?? { color: "#8d8a83", label: e.kind };
                    const lit = active && (e.source === active || e.target === active);
                    return (
                      <line
                        key={`${e.source}-${e.target}-${e.kind}`}
                        x1={a.x}
                        y1={a.y}
                        x2={b.x}
                        y2={b.y}
                        stroke={style.color}
                        strokeDasharray={style.dash}
                        strokeWidth={(lit ? 2 : 1) / view.scale}
                        opacity={active ? (lit ? 0.95 : 0.12) : 0.5}
                      />
                    );
                  })}
                  {g.nodes.map((node) => {
                    const p = pos.get(node.id);
                    if (!p) return null;
                    const dim = active && node.id !== active && !neighbours.has(node.id);
                    const r = (4 + Math.min(8, Math.sqrt(node.degree) * 2)) / Math.sqrt(view.scale);
                    return (
                      <g key={node.id}>
                        <circle
                          data-testid="graph-node"
                          cx={p.x}
                          cy={p.y}
                          r={r}
                          fill={colour(node)}
                          stroke={node.id === selected ? "#e8cd85" : node.id === g.focus ? "#ffffff" : "#0a0a0b"}
                          strokeWidth={(node.id === selected ? 3 : 1) / view.scale}
                          opacity={dim ? 0.2 : 1}
                          className="cursor-pointer"
                          onPointerEnter={() => setHover(node.id)}
                          onPointerLeave={() => setHover(null)}
                          onClick={() => setSelected(node.id === selected ? null : node.id)}
                        >
                          <title>{node.title}</title>
                        </circle>
                        {(node.id === active || (view.scale >= 2.2 && !dim)) && (
                          <text x={p.x + r + 3} y={p.y + 4} fontSize={12 / view.scale} fill="#e9e6df" className="pointer-events-none">
                            {node.title}
                          </text>
                        )}
                      </g>
                    );
                  })}
                </g>
              </svg>
            </div>
            <p className="mt-2 text-xs text-mute">
              Showing {g.nodes.length} of {g.ideas_total} active ideas and {g.edges.length} links ({g.links_total} recorded in all). Ideas
              with the most links are shown first.
            </p>
          </div>
          <div className="space-y-4">
            <Card title={chosen ? "Selected idea" : "How to read it"}>
              {chosen ? (
                <div className="space-y-2 text-sm">
                  <Link href={`/ideas/view?id=${chosen.id}`} className="font-medium hover:text-gold">
                    {chosen.title}
                  </Link>
                  <div className="flex flex-wrap gap-1.5">
                    <Badge>{LAYER_LABEL[chosen.layer] ?? chosen.layer}</Badge>
                    {chosen.theme && <Badge tone="gold">{chosen.theme}</Badge>}
                    {chosen.archetype && <Badge>{chosen.archetype.replaceAll("_", " ")}</Badge>}
                  </div>
                  {chosenLinks.length === 0 ? (
                    <p className="text-mute">No links to other ideas shown here.</p>
                  ) : (
                    <ul className="space-y-1">
                      {chosenLinks.map((e) => {
                        const outgoing = e.source === chosen.id;
                        const other = byId.get(outgoing ? e.target : e.source);
                        if (!other) return null;
                        const label = (!outgoing && INCOMING_LABEL[e.kind]) || LINK_STYLE[e.kind]?.label || e.kind;
                        return (
                          <li key={`${e.source}-${e.target}-${e.kind}`} className="flex items-baseline gap-1.5">
                            <span className="shrink-0 whitespace-nowrap text-[11px]" style={{ color: LINK_STYLE[e.kind]?.color }}>
                              {label.toLowerCase()}
                            </span>
                            <button className="text-left hover:text-gold" onClick={() => setSelected(other.id)}>
                              {other.title}
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                  <div className="flex flex-wrap gap-2 pt-1">
                    <Button small tone="gold" onClick={() => router.push(`/ideas/view?id=${chosen.id}`)}>
                      Open idea
                    </Button>
                    {chosen.id !== focus && (
                      <Button small onClick={() => router.push(`/graph?focus=${chosen.id}`)}>
                        Show only its neighbourhood
                      </Button>
                    )}
                  </div>
                </div>
              ) : (
                <p className="text-sm text-mute">
                  Bigger points have more links. Hover a point to light up its relatives, click it for details. Grey points are ideas not
                  sorted into a category yet.
                </p>
              )}
            </Card>
            <Card title="Categories">
              <ul className="space-y-1 text-sm">
                {legend.map(([id, t]) => (
                  <li key={id} className="flex items-center gap-2">
                    <span
                      className="inline-block h-2.5 w-2.5 rounded-full"
                      style={{ background: id ? PALETTE[(themeIndex.get(id) ?? 0) % PALETTE.length] : NO_THEME }}
                    />
                    <span className="flex-1">{t.name}</span>
                    <span className="text-xs text-mute">{t.count}</span>
                  </li>
                ))}
              </ul>
            </Card>
            <Card title="Links">
              {kinds.length === 0 ? (
                <p className="text-sm text-mute">No links between these ideas yet.</p>
              ) : (
                <ul className="space-y-1 text-sm">
                  {kinds.map((kind) => (
                    <li key={kind} className="flex items-center gap-2">
                      <svg width="28" height="6" aria-hidden>
                        <line x1="0" y1="3" x2="28" y2="3" stroke={LINK_STYLE[kind]?.color ?? "#8d8a83"} strokeWidth="2" strokeDasharray={LINK_STYLE[kind]?.dash} />
                      </svg>
                      {LINK_STYLE[kind]?.label ?? kind}
                      <span className="ml-auto text-xs text-mute">{g.edges.filter((e) => e.kind === kind).length}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}

export default function GraphPage() {
  return (
    <Suspense fallback={<Loading />}>
      <GraphView />
    </Suspense>
  );
}
