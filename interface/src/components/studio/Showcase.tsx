"use client";

/** Front + Back product showcase (ADR 0027).
 *
 *  Choose shirt → Choose front artwork → Choose back artwork → Adjust placement →
 *  Preview → Save. Each side has its own layers (saved artwork, used unchanged, and
 *  optional lettering) that move, resize and rotate on their own. "Edit placement" shows
 *  flat, exact positions; "Realistic preview" lays the print into the shirt's folds,
 *  light and washed fabric. Saving keeps both layouts, a transparent 300 dpi print file
 *  per side and the combined showcase picture. */

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { assetUrl, get, send } from "@/lib/api";
import { useAction, useData, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, Empty, ErrorBox, Loading, cx, input, when } from "@/components/ui";
import {
  COLORS,
  DPI,
  FONTS,
  GARMENT,
  PLACEMENTS,
  artLayer,
  artImages,
  blankSide,
  headline,
  artBelow,
  artOver,
  bigHeadline,
  loadImage,
  outside,
  placeInto,
  pngWithDpi,
  printFile,
  renderShowcase,
  textWidth,
  type ArtPick,
  type Colorway,
  type PrintLook,
  type ShirtColor,
  type Showcase,
  type ShowcaseSummary,
  type ShowLayer,
  type Side,
} from "@/lib/showcase";
import { ART_COLORS, artColorName, inkTarget, inkedColor, inkedPreviewUrl, type ArtColor } from "@/lib/artColor";

const STEPS = ["Choose shirt", "Front artwork", "Back artwork", "Adjust placement", "Preview", "Save"] as const;
const SNAP_IN = 0.15;
type Sides = Record<Side, { placement: string; layers: ShowLayer[]; ink: ArtColor; swap: boolean }>;
type ArtInfo = { image: string; width: number | null; height: number | null; title: string };
const inkKey = (art: string | null | undefined, ink: ArtColor, swap: boolean) => `${art}:${ink}:${swap ? 1 : 0}`;

// ---- list -----------------------------------------------------------------------------

export function ShowcaseList() {
  const list = useData(() => get<ShowcaseSummary[]>("/studio/showcases"), []);
  if (list.loading && !list.data) return <Loading />;
  return (
    <div className="space-y-4">
      <Card
        title="Front + Back product showcase"
        right={
          <Link href="/showcase?new=1" className="btn-gold rounded-md px-3 py-1.5 text-sm font-semibold" data-testid="new-showcase">
            New showcase
          </Link>
        }
      >
        <p className="text-sm text-mute">
          Put one artwork on the front of an oversized tee and another on the back, see both together as a realistic product photo, and save the print files.
        </p>
        <p className="mt-1 text-xs text-mute">Choose shirt → Choose front artwork → Choose back artwork → Adjust placement → Preview → Save</p>
      </Card>
      <ErrorBox error={list.error} />
      {list.data && list.data.length === 0 && <Empty>No showcases yet.</Empty>}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4">
        {list.data?.map((s) => (
          <Link key={s.id} href={`/showcase?id=${s.id}`} className="rounded-lg border border-line bg-panel p-2 hover:border-gold/60" data-testid="showcase-card">
            {s.showcase_asset_id ? <img src={assetUrl(s.showcase_asset_id)} alt={s.name} className="aspect-square w-full rounded object-cover" /> : <div className="aspect-square rounded bg-coal" />}
            <div className="mt-1 truncate text-sm font-semibold">{s.name}</div>
            <div className="text-xs text-mute">
              {COLORS.find((c) => c.key === s.color)?.name} · {when(s.updated_at)}
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}

// ---- artwork picker ---------------------------------------------------------------------

function ArtPicker({ chosen, onPick }: { chosen: string | null; onPick: (p: ArtPick) => void }) {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setQuery(q), 300);
    return () => clearTimeout(t);
  }, [q]);
  const picks = useData(() => get<ArtPick[]>("/studio/showcase/artworks", { q: query, limit: 60 }), [query]);
  return (
    <div>
      <input className={cx(input, "mb-2 w-full")} placeholder="Search your saved artwork…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search artwork" />
      <ErrorBox error={picks.error} />
      {picks.loading && !picks.data && <Loading />}
      {picks.data && picks.data.length === 0 && <Empty>No saved artwork matches.</Empty>}
      <div className="grid max-h-[52vh] grid-cols-3 gap-2 overflow-y-auto pr-1 sm:grid-cols-4 lg:grid-cols-5" data-testid="art-picker">
        {picks.data?.map((p) => (
          <button
            key={p.artwork_id}
            onClick={() => onPick(p)}
            aria-pressed={chosen === p.artwork_id}
            title={p.title}
            data-testid="art-pick"
            className={cx("rounded-md border p-1 text-left", chosen === p.artwork_id ? "border-gold ring-1 ring-gold" : "border-line hover:border-gold/60")}
          >
            <div className="art-surface aspect-square overflow-hidden rounded">
              <img src={assetUrl(p.thumbnail)} alt="" className="h-full w-full object-contain" loading="lazy" />
            </div>
            <div className="mt-1 truncate text-[11px]">{p.title}</div>
            {p.design_title && <div className="truncate text-[10px] text-gold">{p.is_lead ? "Studio lead" : `Studio v${p.version_number}`}</div>}
          </button>
        ))}
      </div>
    </div>
  );
}

// ---- one side's placement stage -------------------------------------------------------------

function SideStage({
  side,
  layers,
  blank,
  info,
  ink,
  swap,
  inked,
  selected,
  onSelect,
  onChange,
  onStart,
}: {
  side: Side;
  layers: ShowLayer[];
  blank: string | null;
  info: Record<string, ArtInfo>;
  ink: ArtColor;
  swap: boolean;
  inked: Record<string, string>;
  selected: string | null;
  onSelect: (id: string | null) => void;
  onChange: (layers: ShowLayer[]) => void;
  onStart: () => void;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const area = GARMENT.areas[side];
  const W = area.width_in;
  const H = area.height_in;
  const gw = GARMENT.width / GARMENT.ppi;
  const gh = GARMENT.height / GARMENT.ppi;
  const drag = useRef<null | { mode: "move" | "resize" | "rotate"; id: string; start: { x: number; y: number }; layer: ShowLayer }>(null);
  const [guides, setGuides] = useState({ v: false, h: false });

  const toArea = (e: React.PointerEvent) => {
    const svg = svgRef.current!;
    const pt = svg.createSVGPoint();
    pt.x = e.clientX;
    pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM()!.inverse());
    return { x: p.x - area.x_in, y: p.y - area.y_in };
  };
  const startDrag = (e: React.PointerEvent, mode: "move" | "resize" | "rotate", l: ShowLayer) => {
    e.stopPropagation();
    (e.target as Element).setPointerCapture?.(e.pointerId);
    onSelect(l.id);
    onStart();
    drag.current = { mode, id: l.id, start: toArea(e), layer: l };
  };
  const onMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const p = toArea(e);
    const l0 = d.layer;
    let next: ShowLayer = l0;
    if (d.mode === "move") {
      let x = l0.x + (p.x - d.start.x);
      let y = l0.y + (p.y - d.start.y);
      const v = Math.abs(x - W / 2) < SNAP_IN;
      const h = Math.abs(y - H / 2) < SNAP_IN;
      if (v) x = W / 2;
      if (h) y = H / 2;
      setGuides({ v, h });
      next = { ...l0, x, y };
    } else if (d.mode === "rotate") {
      let deg = (Math.atan2(p.y - l0.y, p.x - l0.x) * 180) / Math.PI + 90;
      if (deg > 180) deg -= 360;
      for (const s of [-180, -90, 0, 90, 180]) if (Math.abs(deg - s) < 4) deg = s;
      next = { ...l0, rotation: Math.round(deg * 10) / 10 };
    } else {
      const r = (-l0.rotation * Math.PI) / 180;
      const local = (q: { x: number; y: number }) => ({
        x: (q.x - l0.x) * Math.cos(r) - (q.y - l0.y) * Math.sin(r),
        y: (q.x - l0.x) * Math.sin(r) + (q.y - l0.y) * Math.cos(r),
      });
      const a = local(d.start);
      const b = local(p);
      if (l0.kind === "text" || l0.lock_aspect) {
        const f = Math.max(0.05, Math.hypot(b.x, b.y) / Math.max(0.01, Math.hypot(a.x, a.y)));
        next = l0.kind === "text" ? { ...l0, h: l0.h * f, w: textWidth({ ...l0, h: l0.h * f }) } : { ...l0, w: l0.w * f, h: l0.h * f };
      } else {
        next = { ...l0, w: Math.max(0.2, Math.abs(b.x) * 2), h: Math.max(0.2, Math.abs(b.y) * 2) };
      }
    }
    onChange(layers.map((l) => (l.id === d.id ? next : l)));
  };
  const endDrag = () => {
    drag.current = null;
    setGuides({ v: false, h: false });
  };
  const handle = 0.32;
  const bad = layers.some((l) => outside(l, side));
  return (
    <svg
      ref={svgRef}
      viewBox={`3 0 ${gw - 6} ${gh}`}
      className="w-full rounded-md bg-[#cfccc6]"
      style={{ touchAction: "none" }}
      onPointerMove={onMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onPointerDown={() => onSelect(null)}
      data-testid={`stage-${side}`}
    >
      {blank ? <image href={blank} x={0} y={0} width={gw} height={gh} /> : <rect x={8} y={2} width={24} height={29} fill="#333" />}
      <g transform={`translate(${area.x_in} ${area.y_in})`}>
        <rect x={0} y={0} width={W} height={H} fill="none" stroke={bad ? "#e5484d" : "#c9a227"} strokeWidth={0.07} strokeDasharray="0.4 0.25" data-testid={`print-area-${side}`} />
        {guides.v && <line x1={W / 2} y1={-0.5} x2={W / 2} y2={H + 0.5} stroke="#c9a227" strokeWidth={0.05} />}
        {guides.h && <line x1={-0.5} y1={H / 2} x2={W + 0.5} y2={H / 2} stroke="#c9a227" strokeWidth={0.05} />}
        {layers.map((l) => {
          const img = l.artwork_id ? info[l.artwork_id] : undefined;
          return (
            <g key={l.id} transform={`translate(${l.x} ${l.y}) rotate(${l.rotation})`} onPointerDown={(e) => startDrag(e, "move", l)} style={{ cursor: "move" }} data-testid={`layer-${side}-${l.kind}`}>
              {l.kind === "art" ? (
                img ? <image href={ink === "original" ? assetUrl(img.image) : inked[inkKey(l.artwork_id, ink, swap)] ?? assetUrl(img.image)} x={-l.w / 2} y={-l.h / 2} width={l.w} height={l.h} preserveAspectRatio="none" /> : <rect x={-l.w / 2} y={-l.h / 2} width={l.w} height={l.h} fill="#555" />
              ) : (
                <text x={0} y={0} textAnchor="middle" dominantBaseline="central" fontFamily={`"${l.font}"`} fontWeight={l.bold ? "bold" : "normal"} fontStyle={l.italic ? "italic" : "normal"} fontSize={l.h} fill={inkedColor(l.color, ink)} style={{ whiteSpace: "pre" }}>
                  {l.text}
                </text>
              )}
              <rect x={-l.w / 2} y={-l.h / 2} width={l.w} height={l.h} fill="transparent" stroke={outside(l, side) ? "#e5484d" : l.id === selected ? "#c9a227" : "transparent"} strokeWidth={0.06} />
              {l.id === selected && (
                <>
                  {(
                    [
                      [-1, -1],
                      [1, -1],
                      [1, 1],
                      [-1, 1],
                    ] as [number, number][]
                  ).map(([sx, sy]) => (
                    <rect key={`${sx}${sy}`} x={(sx * l.w) / 2 - handle / 2} y={(sy * l.h) / 2 - handle / 2} width={handle} height={handle} fill="#c9a227" stroke="#141414" strokeWidth={0.04} style={{ cursor: "nwse-resize" }} onPointerDown={(e) => startDrag(e, "resize", l)} data-testid="resize-handle" />
                  ))}
                  <line x1={0} y1={-l.h / 2} x2={0} y2={-l.h / 2 - handle * 2.5} stroke="#c9a227" strokeWidth={0.04} />
                  <circle cx={0} cy={-l.h / 2 - handle * 2.5} r={handle * 0.6} fill="#c9a227" stroke="#141414" strokeWidth={0.04} style={{ cursor: "grab" }} onPointerDown={(e) => startDrag(e, "rotate", l)} data-testid="rotate-handle" />
                </>
              )}
            </g>
          );
        })}
      </g>
    </svg>
  );
}

// ---- the editor --------------------------------------------------------------------------

function emptySides(): Sides {
  return { front: { placement: "center_chest", layers: [], ink: "original", swap: false }, back: { placement: "full_back", layers: [], ink: "original", swap: false } };
}

/** A try-on prepared elsewhere (a result's "Try on a shirt"): art for each side, the
 *  slogan as back lettering, the shirt colour and the project it is for. */
export type ShowcaseStart = {
  front?: ArtPick;
  back?: ArtPick;
  frontPlacement?: string;
  backPlacement?: string;
  headline?: string;
  headlineSide?: "front" | "back";
  /** "behind": large lettering the artwork overlaps (ADR 0033). */
  headlineLayout?: "above" | "behind";
  color?: ShirtColor;
  name?: string;
};

export function ShowcaseEditor({
  existing,
  onSaved,
  initialStep,
  initialArt,
  initialSet,
  projectId,
}: {
  existing: Showcase | null;
  onSaved: (s: Showcase) => void;
  initialStep?: number;
  initialArt?: { side: Side; pick: ArtPick };
  initialSet?: ShowcaseStart;
  projectId?: string | null;
}) {
  const { operator } = useOperator();
  const act = useAction();
  const [step, setStep] = useState(initialStep ?? (existing ? 3 : 0));
  const [view, setView] = useState<"edit" | "preview">((initialStep ?? 0) >= 4 ? "preview" : "edit");
  const [color, setColor] = useState<ShirtColor>(existing?.color ?? initialSet?.color ?? "washed_black");
  const [look, setLook] = useState<PrintLook>(existing?.print_look ?? "soft_wash");
  const [name, setName] = useState(existing?.name ?? initialSet?.name ?? "Front + back tee");
  const [sides, setSides] = useState<Sides>(() =>
    existing
      ? {
          front: { placement: existing.front.placement, layers: existing.front.layers, ink: existing.front.ink ?? "original", swap: existing.front.ink_swap ?? false },
          back: { placement: existing.back.placement, layers: existing.back.layers, ink: existing.back.ink ?? "original", swap: existing.back.ink_swap ?? false },
        }
      : emptySides(),
  );
  const [info, setInfo] = useState<Record<string, ArtInfo>>(() =>
    Object.fromEntries(Object.entries(existing?.artworks ?? {}).map(([k, v]) => [k, { image: v.image, width: v.width, height: v.height, title: v.title }])),
  );
  const [sel, setSel] = useState<{ side: Side; id: string } | null>(null);
  const [blanks, setBlanks] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<string | null>(null);
  const [rendering, setRendering] = useState(false);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [saved, setSaved] = useState<Showcase | null>(existing);
  const history = useRef<Sides[]>([]);
  const future = useRef<Sides[]>([]);
  const [, bump] = useState(0);

  // blank shirts for the placement editor and the shirt picker
  useEffect(() => {
    let live = true;
    for (const c of COLORS)
      for (const s of ["front", "back"] as Side[]) {
        const key = `${c.key}-${s}`;
        if (blanks[key]) continue;
        void blankSide(s, c.key).then((u) => live && setBlanks((b) => ({ ...b, [key]: u })));
      }
    return () => {
      live = false;
    };
  }, []);

  const images = useMemo(() => Object.fromEntries(Object.entries(info).map(([k, v]) => [k, v.image])), [info]);

  // Artwork Color: which side(s) the next choice applies to, and the inked art for the editor
  const [inkScope, setInkScope] = useState<Side | "both">("both");
  const [inked, setInked] = useState<Record<string, string>>({});
  useEffect(() => {
    let live = true;
    for (const s of ["front", "back"] as Side[]) {
      const { ink, swap } = sides[s];
      if (ink === "original") continue;
      for (const l of sides[s].layers) {
        const art = l.kind === "art" && l.artwork_id ? info[l.artwork_id] : undefined;
        const key = inkKey(l.artwork_id, ink, swap);
        if (!art || inked[key]) continue;
        void loadImage(assetUrl(art.image)).then((img) => live && setInked((m) => ({ ...m, [key]: inkedPreviewUrl(img, ink, swap) })));
      }
    }
    return () => {
      live = false;
    };
  }, [sides, info, inked]);
  const inkSides: Side[] = inkScope === "both" ? ["front", "back"] : [inkScope];
  const setInk = (ink: ArtColor) => commit(Object.fromEntries((["front", "back"] as Side[]).map((s) => [s, inkSides.includes(s) ? { ...sides[s], ink } : sides[s]])) as Sides);
  const setSwap = (swap: boolean) => commit(Object.fromEntries((["front", "back"] as Side[]).map((s) => [s, inkSides.includes(s) ? { ...sides[s], swap } : sides[s]])) as Sides);
  const scopeSwap = sides[inkSides[0]!].swap;
  const isInk = (k: ArtColor) => k === "black_ink" || k === "white_ink";
  const sideInk = (s: Side) => artColorName(sides[s].ink) + (isInk(sides[s].ink) ? ` on ${inkTarget(sides[s].ink, sides[s].swap)}` : "");
  const scopeInk: ArtColor | null = inkSides.every((s) => sides[s].ink === sides[inkSides[0]!].ink) ? sides[inkSides[0]!].ink : null;

  // colorways: reusable shirt colour + print look + each side's Artwork Color
  const colorways = useData(() => get<Colorway[]>("/studio/colorways"), []);
  const [cwName, setCwName] = useState("");
  const cwAct = useAction();
  const saveColorway = () =>
    cwAct.run(async () => {
      await send<Colorway>("POST", "/studio/colorways", {
        actor: operator,
        name: cwName.trim(),
        color,
        print_look: look,
        front_ink: sides.front.ink,
        back_ink: sides.back.ink,
        front_ink_swap: sides.front.swap,
        back_ink_swap: sides.back.swap,
      });
      setCwName("");
      await colorways.reload();
    });
  const applyColorway = (cw: Colorway) => {
    setColor(cw.color);
    setLook(cw.print_look);
    commit({ front: { ...sides.front, ink: cw.front_ink, swap: cw.front_ink_swap }, back: { ...sides.back, ink: cw.back_ink, swap: cw.back_ink_swap } });
  };

  // export the transparent print files exactly as they would be saved
  const exportAct = useAction();
  const exportPrints = () =>
    exportAct.run(async () => {
      await document.fonts?.ready;
      const imgs = await artImages([...sides.front.layers, ...sides.back.layers], images);
      const slug = (name.trim() || "showcase").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
      for (const s of ["front", "back"] as Side[]) {
        if (!sides[s].layers.length) continue;
        const blob = pngWithDpi(printFile(s, sides[s].layers, imgs, sides[s].ink, sides[s].swap), DPI);
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${slug}-${s}-${sides[s].ink.replace("_", "-")}${sides[s].swap && isInk(sides[s].ink) ? "-swapped" : ""}-${DPI}dpi.png`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 60_000);
      }
    });

  // realistic preview: re-rendered whenever something changes while it is showing
  useEffect(() => {
    if (view !== "preview") return;
    let live = true;
    setRendering(true);
    setRenderError(null);
    const t = setTimeout(() => {
      renderShowcase({ color, look, front: sides.front.layers, back: sides.back.layers, frontInk: sides.front.ink, backInk: sides.back.ink, frontSwap: sides.front.swap, backSwap: sides.back.swap }, images, "preview")
        .then((cv) => live && setPreview(cv.toDataURL("image/jpeg", 0.9)))
        .catch((e) => live && setRenderError(e instanceof Error ? e.message : String(e)))
        .finally(() => live && setRendering(false));
    }, 60);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [view, color, look, sides, images]);

  const remember = () => {
    history.current = [...history.current.slice(-59), sides];
    future.current = [];
    bump((n) => n + 1);
  };
  const commit = (next: Sides) => {
    remember();
    setSides(next);
  };
  const setLayers = (side: Side, layers: ShowLayer[], record = true) => {
    const next = { ...sides, [side]: { ...sides[side], layers } };
    if (record) commit(next);
    else setSides(next);
  };
  const undo = () => {
    const prev = history.current.pop();
    if (!prev) return;
    future.current = [sides, ...future.current];
    setSides(prev);
    bump((n) => n + 1);
  };
  const redo = () => {
    const [next, ...rest] = future.current;
    if (!next) return;
    future.current = rest;
    history.current = [...history.current, sides];
    setSides(next);
    bump((n) => n + 1);
  };

  const mainArt = (side: Side) => sides[side].layers.find((l) => l.kind === "art") ?? null;
  const pickArt = (side: Side, p: ArtPick) => {
    setInfo((i) => ({ ...i, [p.artwork_id]: { image: p.image, width: p.width, height: p.height, title: p.title } }));
    const cur = mainArt(side);
    const fresh = artLayer(p, side, sides[side].placement);
    const layers = cur ? sides[side].layers.map((l) => (l.id === cur.id ? { ...fresh, id: cur.id } : l)) : [...sides[side].layers, fresh];
    setLayers(side, layers);
    setSel({ side, id: cur?.id ?? fresh.id });
  };
  // Opened from the Studio with an artwork for one side (?artwork=&side=): put it there.
  useEffect(() => {
    if (!initialArt) return;
    pickArt(initialArt.side, initialArt.pick);
    go(3);
  }, []);
  // Opened from a result's "Try on a shirt": both sides and the lettering at once.
  useEffect(() => {
    if (!initialSet || existing) return;
    const next = emptySides();
    const picks: [Side, ArtPick | undefined, string | undefined][] = [
      ["front", initialSet.front, initialSet.frontPlacement],
      ["back", initialSet.back, initialSet.backPlacement],
    ];
    for (const [side, p, placement] of picks) {
      if (!p) continue;
      setInfo((i) => ({ ...i, [p.artwork_id]: { image: p.image, width: p.width, height: p.height, title: p.title } }));
      const key = placement && PLACEMENTS[side].some((q) => q.key === placement) ? placement : next[side].placement;
      next[side] = { ...next[side], placement: key, layers: [artLayer(p, side, key)] };
    }
    if (initialSet.headline?.trim()) {
      const side = initialSet.headlineSide ?? (initialSet.back ? "back" : "front");
      const behind = initialSet.headlineLayout === "behind";
      const words = behind ? bigHeadline(initialSet.headline.trim(), side) : headline(initialSet.headline.trim(), side);
      // The words are the first layer, so the art is drawn over them either way.
      const layers = next[side].layers.map((l) => (l.kind === "art" ? (behind ? artOver(l, words, side) : artBelow(l, words, side)) : l));
      next[side] = { ...next[side], layers: [words, ...layers] };
    }
    setSides(next);
    go(3);
  }, []);
  const clearArt = (side: Side) => setLayers(side, sides[side].layers.filter((l) => l.kind !== "art"));
  const choosePlacement = (side: Side, key: string) => {
    const cur = mainArt(side);
    const next = { ...sides, [side]: { ...sides[side], placement: key, layers: cur ? sides[side].layers.map((l) => (l.id === cur.id ? placeInto(l, side, key) : l)) : sides[side].layers } };
    commit(next);
  };
  const headlineLayer = sides.back.layers.find((l) => l.kind === "text") ?? null;
  const setHeadline = (text: string) => {
    if (!text.trim()) {
      if (headlineLayer) setLayers("back", sides.back.layers.filter((l) => l.id !== headlineLayer.id));
      return;
    }
    if (headlineLayer) {
      const l = { ...headlineLayer, text };
      setLayers("back", sides.back.layers.map((x) => (x.id === l.id ? { ...l, w: textWidth(l) } : x)), false);
    } else {
      // lettering sits behind the illustration, like a headline the art overlaps
      setLayers("back", [headline(text, "back"), ...sides.back.layers]);
    }
  };

  const selected = sel ? sides[sel.side].layers.find((l) => l.id === sel.id) ?? null : null;
  const patch = (p: Partial<ShowLayer>, record = true) => {
    if (!sel || !selected) return;
    const m = { ...selected, ...p };
    const l = m.kind === "text" ? { ...m, w: textWidth(m) } : m;
    setLayers(sel.side, sides[sel.side].layers.map((x) => (x.id === l.id ? l : x)), record);
  };
  const reorder = (dir: -1 | 1) => {
    if (!sel) return;
    const ls = [...sides[sel.side].layers];
    const i = ls.findIndex((l) => l.id === sel.id);
    const j = i + dir;
    if (i < 0 || j < 0 || j >= ls.length) return;
    [ls[i], ls[j]] = [ls[j]!, ls[i]!];
    setLayers(sel.side, ls);
  };

  const warnings = useMemo(() => {
    const out: string[] = [];
    for (const side of ["front", "back"] as Side[])
      for (const l of sides[side].layers) {
        const what = l.kind === "text" ? `Lettering "${l.text.slice(0, 20)}"` : (l.artwork_id && info[l.artwork_id]?.title) || "Artwork";
        if (outside(l, side)) out.push(`${what} on the ${side} extends outside the print area.`);
        if (l.kind === "art" && l.artwork_id) {
          const px = info[l.artwork_id]?.width;
          if (px) {
            const dpi = Math.round(px / l.w);
            if (dpi < 150) out.push(`${what} on the ${side} prints at about ${dpi} dpi at this size (enlarged); it may look soft.`);
          }
        }
      }
    if (!sides.front.layers.length) out.push("The front is blank.");
    if (!sides.back.layers.length) out.push("The back is blank.");
    return out;
  }, [sides, info]);

  const hasArt = sides.front.layers.some((l) => l.kind === "art") || sides.back.layers.some((l) => l.kind === "art");
  const go = (n: number) => {
    setStep(n);
    if (n === 3) setView("edit");
    if (n === 4) setView("preview");
  };

  const save = (asNew: boolean) =>
    act.run(async () => {
      const showcase = await renderShowcase({ color, look, front: sides.front.layers, back: sides.back.layers, frontInk: sides.front.ink, backInk: sides.back.ink, frontSwap: sides.front.swap, backSwap: sides.back.swap }, images, "final");
      const imgs = await artImages([...sides.front.layers, ...sides.back.layers], images);
      const side = (s: Side) => ({
        placement: sides[s].placement,
        layers: sides[s].layers,
        ink: sides[s].ink,
        ink_swap: sides[s].swap,
        print_png: sides[s].layers.length ? printFile(s, sides[s].layers, imgs, sides[s].ink, sides[s].swap).toDataURL("image/png") : null,
      });
      const body = { actor: operator, name, color, print_look: look, front: side("front"), back: side("back"), warnings, showcase_png: showcase.toDataURL("image/png"), project_id: projectId ?? existing?.project_id ?? null };
      const r = saved && !asNew ? await send<Showcase>("PUT", `/studio/showcases/${saved.id}`, body) : await send<Showcase>("POST", "/studio/showcases", body);
      setSaved(r);
      onSaved(r);
    });

  const selectedSide = sel?.side;
  return (
    <div className="space-y-4" data-testid="showcase-editor">
      <ol className="flex flex-wrap gap-1 text-xs" aria-label="Steps">
        {STEPS.map((s, i) => (
          <li key={s}>
            <button
              onClick={() => go(i)}
              disabled={i > 2 && !hasArt}
              aria-current={i === step ? "step" : undefined}
              className={cx("rounded-full border px-3 py-1", i === step ? "border-gold bg-coal text-gold" : "border-line text-mute hover:text-gold", i > 2 && !hasArt && "opacity-40")}
            >
              {i + 1}. {s}
            </button>
          </li>
        ))}
      </ol>

      {step === 0 && (
        <Card title="1. Choose shirt">
          <p className="text-sm">
            <b>Oversized drop-shoulder tee</b> <span className="text-mute">· boxy heavyweight cut, dropped shoulders, wide short sleeves, thick rib collar, mineral-washed.</span>
          </p>
          <div className="mt-3 grid grid-cols-3 gap-3" role="radiogroup" aria-label="Shirt colour">
            {COLORS.map((c) => (
              <button key={c.key} role="radio" aria-checked={color === c.key} onClick={() => setColor(c.key)} data-testid={`color-${c.key}`} className={cx("rounded-lg border p-2", color === c.key ? "border-gold ring-1 ring-gold" : "border-line hover:border-gold/60")}>
                {blanks[`${c.key}-front`] ? <img src={blanks[`${c.key}-front`]} alt="" className="w-full" /> : <div className="aspect-[40/33] rounded" style={{ background: c.hex }} />}
                <div className="mt-1 text-sm font-semibold">{c.name}</div>
              </button>
            ))}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
            <span className="text-mute">Print look:</span>
            {(
              [
                ["soft_wash", "Soft, washed-in"],
                ["clean", "Clean and bright"],
              ] as const
            ).map(([k, label]) => (
              <Button key={k} small tone={look === k ? "gold" : "plain"} onClick={() => setLook(k)}>
                {label}
              </Button>
            ))}
          </div>
          <div className="mt-4 flex justify-end">
            <Button tone="gold" onClick={() => go(1)}>
              Next: front artwork
            </Button>
          </div>
        </Card>
      )}

      {(step === 1 || step === 2) &&
        (() => {
          const side: Side = step === 1 ? "front" : "back";
          const cur = mainArt(side);
          return (
            <Card title={step === 1 ? "2. Choose front artwork" : "3. Choose back artwork"}>
              <p className="mb-2 text-sm text-mute">
                {side === "front" ? "A small emblem, symbol or chest graphic works best on the front." : "A large illustration works best on the back. You can add headline lettering too."}
              </p>
              <div className="mb-3 flex flex-wrap items-center gap-1 text-sm">
                <span className="mr-1 text-mute">Placement:</span>
                {PLACEMENTS[side].map((p) => (
                  <Button key={p.key} small tone={sides[side].placement === p.key ? "gold" : "plain"} title={p.hint} onClick={() => choosePlacement(side, p.key)}>
                    {p.name}
                  </Button>
                ))}
              </div>
              <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_260px]">
                <ArtPicker chosen={cur?.artwork_id ?? null} onPick={(p) => pickArt(side, p)} />
                <div className="space-y-2">
                  {blanks[`${color}-${side}`] && <SideStage side={side} layers={sides[side].layers} blank={blanks[`${color}-${side}`]!} info={info} ink={sides[side].ink} swap={sides[side].swap} inked={inked} selected={null} onSelect={() => undefined} onChange={() => undefined} onStart={() => undefined} />}
                  <div className="text-xs">
                    {cur?.artwork_id ? (
                      <span>
                        Chosen: <b>{info[cur.artwork_id]?.title}</b>{" "}
                        <button className="text-mute hover:text-bad" onClick={() => clearArt(side)}>
                          (remove)
                        </button>
                      </span>
                    ) : (
                      <span className="text-mute">Nothing chosen: the {side} stays blank.</span>
                    )}
                  </div>
                  {side === "back" && (
                    <label className="block text-xs text-mute">
                      Headline lettering (optional)
                      <input className={cx(input, "mt-1 w-full")} value={headlineLayer?.text ?? ""} placeholder="e.g. IRON WILL" onFocus={remember} onChange={(e) => setHeadline(e.target.value)} aria-label="Headline lettering" />
                    </label>
                  )}
                </div>
              </div>
              <div className="mt-4 flex justify-between">
                <Button tone="ghost" onClick={() => go(step - 1)}>
                  Back
                </Button>
                <Button tone="gold" disabled={step === 2 && !hasArt} onClick={() => go(step + 1)}>
                  {step === 1 ? "Next: back artwork" : "Next: adjust placement"}
                </Button>
              </div>
            </Card>
          );
        })()}

      {step >= 3 && (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
          <Card
            title={STEPS[step] === "Save" ? "6. Save" : step === 3 ? "4. Adjust placement" : "5. Preview"}
            right={
              <div className="flex items-center gap-2">
                <div className="flex overflow-hidden rounded-md border border-gold text-xs font-semibold" role="tablist" aria-label="View">
                  <button role="tab" aria-selected={view === "edit"} onClick={() => setView("edit")} className={cx("px-3 py-1.5", view === "edit" ? "bg-gold text-ink" : "text-gold")} data-testid="view-edit">
                    Edit placement
                  </button>
                  <button role="tab" aria-selected={view === "preview"} onClick={() => setView("preview")} className={cx("px-3 py-1.5", view === "preview" ? "bg-gold text-ink" : "text-gold")} data-testid="view-preview">
                    Realistic preview
                  </button>
                </div>
                {view === "edit" && (
                  <>
                    <Button small tone="ghost" disabled={!history.current.length} onClick={undo}>
                      Undo
                    </Button>
                    <Button small tone="ghost" disabled={!future.current.length} onClick={redo}>
                      Redo
                    </Button>
                  </>
                )}
              </div>
            }
          >
            {view === "edit" ? (
              <div>
                <div className="grid gap-3 md:grid-cols-2">
                  {(["front", "back"] as Side[]).map((s) => (
                    <div key={s}>
                      <div className="mb-1 flex items-center justify-between text-xs">
                        <b className={cx(selectedSide === s && "text-gold")}>{s === "front" ? "Front" : "Back"}</b>
                        <span className="text-mute">
                          print area {GARMENT.areas[s].width_in} × {GARMENT.areas[s].height_in} in
                        </span>
                      </div>
                      <SideStage
                        side={s}
                        layers={sides[s].layers}
                        blank={blanks[`${color}-${s}`] ?? null}
                        info={info}
                        ink={sides[s].ink}
                        swap={sides[s].swap}
                        inked={inked}
                        selected={sel?.side === s ? sel.id : null}
                        onSelect={(id) => setSel(id ? { side: s, id } : null)}
                        onChange={(ls) => setLayers(s, ls, false)}
                        onStart={remember}
                      />
                    </div>
                  ))}
                </div>
                <p className="mt-2 text-xs text-mute">Drag to move, drag a corner to resize, drag the round handle to rotate. Each side moves on its own. The dashed box is what prints.</p>
              </div>
            ) : (
              <div>
                {renderError && <ErrorBox error={renderError} />}
                {preview ? (
                  <img src={preview} alt="Front and back showcase" className={cx("w-full rounded-md", rendering && "opacity-70")} data-testid="showcase-preview" />
                ) : (
                  <Loading what="Rendering the realistic preview" />
                )}
                <p className="mt-2 text-xs text-mute">
                  Your saved artwork is used exactly as it is (lettering, colours and proportions); the preview only bends it with the shirt&apos;s folds and lights it like the fabric. It is a studio-style render made by the app, not a photograph.
                </p>
              </div>
            )}
            {warnings.length > 0 && (
              <ul className="mt-2 space-y-1 text-xs text-warn" data-testid="showcase-warnings">
                {warnings.map((w) => (
                  <li key={w}>⚠ {w}</li>
                ))}
              </ul>
            )}
          </Card>

          <div className="space-y-3">
            <Card title="Shirt">
              <div className="flex flex-wrap gap-1">
                {COLORS.map((c) => (
                  <button key={c.key} onClick={() => setColor(c.key)} aria-pressed={color === c.key} className={cx("flex items-center gap-1 rounded-md border px-2 py-1 text-xs", color === c.key ? "border-gold text-gold" : "border-line")}>
                    <span className="h-3 w-3 rounded-full border border-line" style={{ background: c.hex }} />
                    {c.name}
                  </button>
                ))}
              </div>
              <div className="mt-2 flex gap-1">
                <Button small tone={look === "soft_wash" ? "gold" : "plain"} onClick={() => setLook("soft_wash")}>
                  Soft, washed-in print
                </Button>
                <Button small tone={look === "clean" ? "gold" : "plain"} onClick={() => setLook("clean")}>
                  Clean print
                </Button>
              </div>
            </Card>

            <Card title="Artwork color">
              <div className="flex overflow-hidden rounded-md border border-line text-xs" role="radiogroup" aria-label="Apply to">
                {(
                  [
                    ["front", "Front"],
                    ["back", "Back"],
                    ["both", "Both sides"],
                  ] as const
                ).map(([k, lab]) => (
                  <button key={k} role="radio" aria-checked={inkScope === k} onClick={() => setInkScope(k)} className={cx("flex-1 px-2 py-1", inkScope === k ? "bg-coal text-gold" : "text-mute")} data-testid={`ink-scope-${k}`}>
                    {lab}
                  </button>
                ))}
              </div>
              <div className="mt-2 grid grid-cols-2 gap-1" role="radiogroup" aria-label="Artwork color">
                {ART_COLORS.map((c) => (
                  <button key={c.key} role="radio" aria-checked={scopeInk === c.key} title={c.hint} onClick={() => setInk(c.key)} className={cx("rounded-md border px-2 py-1.5 text-left text-xs", scopeInk === c.key ? "border-gold text-gold" : "border-line")} data-testid={`ink-${c.key}`}>
                    <span className="mr-1 inline-block h-3 w-3 rounded-full border border-line align-middle" style={{ background: c.key === "original" ? "linear-gradient(135deg,#c9a227,#a33,#2a6)" : c.key === "grayscale" ? "linear-gradient(135deg,#eee,#333)" : c.key === "black_ink" ? "#000" : "#fff" }} />
                    {c.name}
                  </button>
                ))}
              </div>
              {scopeInk && isInk(scopeInk) && (
                <div className="mt-2 text-xs">
                  <span className="text-mute">Ink goes on the art&apos;s</span>
                  <div className="mt-1 flex gap-1" role="radiogroup" aria-label="Ink goes on">
                    {[false, true].map((sw) => (
                      <Button key={String(sw)} small tone={scopeSwap === sw ? "gold" : "plain"} onClick={() => setSwap(sw)}>
                        {inkTarget(scopeInk, sw)}
                      </Button>
                    ))}
                  </div>
                  <p className="mt-1 text-[11px] text-mute">For shaded art. Art made for a dark shirt usually wants black ink on its light parts (lettering prints solid, outlines become gaps).</p>
                </div>
              )}
              <p className="mt-2 text-[11px] text-mute" data-testid="ink-status">
                Front: <b>{sideInk("front")}</b> · Back: <b>{sideInk("back")}</b>. The shirt colour stays as chosen. Black and White Ink print in one colour and keep the background transparent.
              </p>
              <div className="mt-3 border-t border-line pt-2">
                <div className="text-xs font-semibold text-mute">Colorways</div>
                {colorways.data && colorways.data.length > 0 ? (
                  <ul className="mt-1 space-y-1 text-xs" data-testid="colorways">
                    {colorways.data.map((cw) => (
                      <li key={cw.id} className="flex items-center gap-1">
                        <span className="h-3 w-3 shrink-0 rounded-full border border-line" style={{ background: COLORS.find((c) => c.key === cw.color)?.hex }} />
                        <span className="min-w-0 flex-1 truncate" title={`${COLORS.find((c) => c.key === cw.color)?.name} tee · front ${artColorName(cw.front_ink)} · back ${artColorName(cw.back_ink)}`}>
                          {cw.name} <span className="text-mute">· {artColorName(cw.front_ink)} / {artColorName(cw.back_ink)}</span>
                        </span>
                        <Button small onClick={() => applyColorway(cw)}>
                          Use
                        </Button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-1 text-[11px] text-mute">None saved yet.</p>
                )}
                <div className="mt-2 flex gap-1">
                  <input className={cx(input, "min-w-0 flex-1 text-xs")} placeholder="Colorway name" value={cwName} onChange={(e) => setCwName(e.target.value)} aria-label="Colorway name" />
                  <Button small disabled={!operator || cwAct.busy || !cwName.trim()} onClick={() => void saveColorway()}>
                    Save colorway
                  </Button>
                </div>
                <ErrorBox error={cwAct.error} />
              </div>
              <div className="mt-3 border-t border-line pt-2">
                <Button small disabled={exportAct.busy || !hasArt} onClick={() => void exportPrints()}>
                  {exportAct.busy ? "Exporting…" : "Download print files"}
                </Button>
                <p className="mt-1 text-[11px] text-mute">Transparent {DPI} dpi PNG for each side, in its Artwork Color, drawn the same way as the preview.</p>
                <ErrorBox error={exportAct.error} />
              </div>
            </Card>

            {step < 5 && (
              <Card title="Layers">
                {(["front", "back"] as Side[]).map((s) => (
                  <div key={s} className="mb-2">
                    <div className="text-xs font-semibold text-mute">{s === "front" ? "Front" : "Back"}</div>
                    <ul className="mt-1 space-y-1 text-xs">
                      {[...sides[s].layers].reverse().map((l) => (
                        <li key={l.id}>
                          <button onClick={() => { setSel({ side: s, id: l.id }); setView("edit"); }} className={cx("flex w-full items-center gap-1 rounded-md border p-1.5 text-left", sel?.id === l.id ? "border-gold bg-coal" : "border-line")}>
                            <span className="min-w-0 flex-1 truncate">{l.kind === "text" ? `Lettering: ${l.text}` : (l.artwork_id && info[l.artwork_id]?.title) || "Artwork"}</span>
                            {outside(l, s) && <Badge tone="warn">outside</Badge>}
                          </button>
                        </li>
                      ))}
                      {sides[s].layers.length === 0 && <li className="text-mute">blank</li>}
                    </ul>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {PLACEMENTS[s].map((p) => (
                        <button key={p.key} title={p.hint} onClick={() => choosePlacement(s, p.key)} className={cx("rounded border px-1.5 py-0.5 text-[11px]", sides[s].placement === p.key ? "border-gold text-gold" : "border-line text-mute hover:text-gold")}>
                          {p.name}
                        </button>
                      ))}
                      <button onClick={() => go(s === "front" ? 1 : 2)} className="rounded border border-line px-1.5 py-0.5 text-[11px] text-mute hover:text-gold">
                        Change art…
                      </button>
                    </div>
                  </div>
                ))}
                <Button
                  small
                  onClick={() => {
                    const s = sel?.side ?? "back";
                    const l = headline("YOUR TEXT", s);
                    setLayers(s, [...sides[s].layers, l]);
                    setSel({ side: s, id: l.id });
                    setView("edit");
                  }}
                >
                  Add lettering{sel ? ` to the ${sel.side}` : " to the back"}
                </Button>
              </Card>
            )}

            {selected && sel && step < 5 && (
              <Card title={selected.kind === "text" ? "Lettering" : "Artwork"}>
                {selected.kind === "text" && (
                  <>
                    <label className="block text-xs text-mute">
                      Wording
                      <input className={cx(input, "mt-1 w-full")} value={selected.text} aria-label="Wording" onFocus={remember} onChange={(e) => patch({ text: e.target.value }, false)} />
                    </label>
                    <div className="mt-2 grid grid-cols-[1fr_auto] gap-2">
                      <label className="text-xs text-mute">
                        Font
                        <select className={cx(input, "mt-1 w-full")} value={selected.font} onChange={(e) => patch({ font: e.target.value })} aria-label="Font">
                          {FONTS.map((f) => (
                            <option key={f} value={f}>
                              {f}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="text-xs text-mute">
                        Colour
                        <input type="color" className="mt-1 block h-8 w-12 rounded border border-line bg-ink" value={selected.color} onChange={(e) => patch({ color: e.target.value })} aria-label="Lettering colour" />
                      </label>
                    </div>
                    <div className="mt-2 flex gap-1">
                      <Button small tone={selected.bold ? "gold" : "plain"} onClick={() => patch({ bold: !selected.bold })}>
                        Bold
                      </Button>
                      <Button small tone={selected.italic ? "gold" : "plain"} onClick={() => patch({ italic: !selected.italic })}>
                        Italic
                      </Button>
                    </div>
                  </>
                )}
                <div className="mt-2 grid grid-cols-2 gap-2 text-xs">
                  {(
                    [
                      ["x", "Centre from left (in)"],
                      ["y", "Centre from top (in)"],
                      ["w", "Width (in)"],
                      ["h", selected.kind === "text" ? "Text size (in)" : "Height (in)"],
                      ["rotation", "Rotation (°)"],
                    ] as const
                  ).map(([k, lab]) => (
                    <label key={k} className="text-mute">
                      {lab}
                      <input
                        type="number"
                        step={k === "rotation" ? 1 : 0.05}
                        className={cx(input, "mt-1 w-full")}
                        value={Math.round(selected[k] * 100) / 100}
                        disabled={selected.kind === "text" && k === "w"}
                        aria-label={lab}
                        onChange={(e) => {
                          if (e.target.value.trim() === "") return;
                          const n = Number(e.target.value);
                          if (!Number.isFinite(n)) return;
                          if ((k === "w" || k === "h") && n <= 0) return;
                          if ((k === "w" || k === "h") && selected.kind === "art" && selected.lock_aspect) {
                            const f = n / selected[k];
                            patch({ w: selected.w * f, h: selected.h * f });
                          } else patch({ [k]: n } as Partial<ShowLayer>);
                        }}
                      />
                    </label>
                  ))}
                </div>
                <div className="mt-2 flex flex-wrap gap-1">
                  <Button small onClick={() => patch({ x: GARMENT.areas[sel.side].width_in / 2 })}>
                    Center left–right
                  </Button>
                  <Button small onClick={() => reorder(1)} title="Bring forward">
                    Forward
                  </Button>
                  <Button small onClick={() => reorder(-1)} title="Send back">
                    Backward
                  </Button>
                  <Button small tone="danger" onClick={() => { setLayers(sel.side, sides[sel.side].layers.filter((l) => l.id !== sel.id)); setSel(null); }}>
                    Remove
                  </Button>
                </div>
              </Card>
            )}

            {step === 5 ? (
              <Card title="Save">
                <label className="block text-xs text-mute">
                  Showcase name
                  <input className={cx(input, "mt-1 w-full")} value={name} onChange={(e) => setName(e.target.value)} aria-label="Showcase name" />
                </label>
                <ErrorBox error={act.error} />
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button tone="gold" disabled={!operator || act.busy || !name.trim() || !hasArt} onClick={() => void save(false)}>
                    {act.busy ? "Saving…" : saved ? "Save changes" : "Save showcase"}
                  </Button>
                  {saved && (
                    <Button tone="ghost" disabled={!operator || act.busy} onClick={() => void save(true)}>
                      Save as new
                    </Button>
                  )}
                </div>
                <p className="mt-2 text-[11px] text-mute">
                  Saves the front and back layouts, a transparent {DPI} dpi print file for each side that has art ({Math.round(GARMENT.areas.front.width_in * DPI)} × {Math.round(GARMENT.areas.front.height_in * DPI)} and {Math.round(GARMENT.areas.back.width_in * DPI)} × {Math.round(GARMENT.areas.back.height_in * DPI)} px) and the combined showcase picture (3000 × 3000 px). Your artwork is not changed.
                </p>
                {saved && (
                  <div className="mt-3 space-y-1 text-xs" data-testid="saved-files">
                    <div className="text-ok">Saved {when(saved.updated_at)} by {saved.updated_by}.</div>
                    {saved.showcase_asset_id && (
                      <a className="block text-gold hover:underline" href={assetUrl(saved.showcase_asset_id)} target="_blank" rel="noreferrer">
                        Showcase picture
                      </a>
                    )}
                    {saved.front_asset_id && (
                      <a className="block text-gold hover:underline" href={assetUrl(saved.front_asset_id)} target="_blank" rel="noreferrer">
                        Front print file (transparent)
                      </a>
                    )}
                    {saved.back_asset_id && (
                      <a className="block text-gold hover:underline" href={assetUrl(saved.back_asset_id)} target="_blank" rel="noreferrer">
                        Back print file (transparent)
                      </a>
                    )}
                  </div>
                )}
              </Card>
            ) : (
              <div className="flex justify-between">
                <Button tone="ghost" onClick={() => go(step - 1)}>
                  Back
                </Button>
                <Button tone="gold" onClick={() => go(step + 1)}>
                  {step === 3 ? "Next: preview" : "Next: save"}
                </Button>
              </div>
            )}
            {step === 5 && (
              <Button tone="ghost" onClick={() => go(4)}>
                Back
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
