"use client";

/** Arrange artwork and text on a product (ADR 0026).
 *
 *  Art and text are separate layers on the product's print area, measured in inches.
 *  Drag to move; corner handles resize (art keeps its proportions unless that is turned
 *  off); the round handle rotates. Guides snap to the centre lines, and anything outside
 *  the print area is flagged. Saving renders the print file (300 dpi, transparent) and a
 *  product picture in the browser from exactly what is on screen, and keeps the layers so
 *  the layout can be reopened. The artwork itself is never changed. */

import { useEffect, useMemo, useRef, useState } from "react";
import { assetUrl, send } from "@/lib/api";
import { useAction, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, ErrorBox, cx, input } from "@/components/ui";
import type { ArrLayer, Arrangement, Design, ProductInfo, ProductKey, Version } from "@/lib/studio";
import { ART_COLORS, inkTarget, inkedColor, inkedImage, inkedPreviewUrl, type ArtColor } from "@/lib/artColor";

const DPI = 300;
const SNAP_IN = 0.15;
const FONTS = ["Impact", "Arial Black", "Arial", "Georgia", "Times New Roman", "Courier New", "Trebuchet MS", "Verdana"];

interface Scene {
  w: number;
  h: number;
  ox: number; // print area offset in the scene (inches)
  oy: number;
  path: string; // product outline, in scene inches
  extra?: string;
  colors: { name: string; hex: string }[];
  note: string;
}

function sceneFor(p: ProductInfo): Scene {
  if (p.key === "tee_back") {
    return {
      w: 24,
      h: 29,
      ox: (24 - p.width_in) / 2,
      oy: 4.5,
      path: "M7,1 Q12,2.2 17,1 L23,4 L24,10.5 L19.5,11.5 L19.5,28 L4.5,28 L4.5,11.5 L0,10.5 L1,4 Z",
      colors: [
        { name: "Black", hex: "#141414" },
        { name: "Charcoal", hex: "#3a3d40" },
        { name: "White", hex: "#f4f4f2" },
        { name: "Bone", hex: "#e9e2d2" },
      ],
      note: "Back of the shirt; the print area starts about 3.5 in below the collar.",
    };
  }
  if (p.key === "hat_front") {
    const ox = (9 - p.width_in) / 2;
    return {
      w: 9,
      h: 6.8,
      ox,
      oy: 1.4,
      path: "M0.8,5 C0.8,1.2 3,0.3 4.5,0.3 C6,0.3 8.2,1.2 8.2,5 Z",
      extra: "M0.3,5 Q4.5,6.9 8.7,5 Q4.5,5.7 0.3,5 Z",
      colors: [
        { name: "Black", hex: "#141414" },
        { name: "Charcoal", hex: "#3a3d40" },
        { name: "Khaki", hex: "#c8b58c" },
        { name: "White", hex: "#f4f4f2" },
      ],
      note: "Front panel of a structured cap, seen flat.",
    };
  }
  return {
    w: p.width_in + 1.5,
    h: p.height_in + 3,
    ox: 0.75,
    oy: 1.5,
    path: `M0.75,1.5 h${p.width_in} v${p.height_in} h-${p.width_in} Z`,
    colors: [
      { name: "Stainless", hex: "#c9ccd1" },
      { name: "Black", hex: "#141414" },
      { name: "White", hex: "#f4f4f2" },
    ],
    note: "The tumbler unrolled flat: the left and right edges meet at the seam.",
  };
}

const uid = () => Math.random().toString(36).slice(2, 10);

function textWidth(l: ArrLayer): number {
  if (typeof document === "undefined") return l.w;
  const c = document.createElement("canvas").getContext("2d");
  if (!c) return l.w;
  c.font = fontCss(l, 100);
  return Math.max(0.1, (c.measureText(l.text || " ").width / 100) * l.h);
}

function fontCss(l: ArrLayer, px: number): string {
  return `${l.italic ? "italic " : ""}${l.bold ? "bold " : ""}${px}px "${l.font}"`;
}

function corners(l: ArrLayer): { x: number; y: number }[] {
  const r = (l.rotation * Math.PI) / 180;
  const cos = Math.cos(r);
  const sin = Math.sin(r);
  const pts: [number, number][] = [
    [-l.w / 2, -l.h / 2],
    [l.w / 2, -l.h / 2],
    [l.w / 2, l.h / 2],
    [-l.w / 2, l.h / 2],
  ];
  return pts.map(([x, y]) => ({ x: l.x + x * cos - y * sin, y: l.y + x * sin + y * cos }));
}

function layerName(l: ArrLayer, versions: Map<string, Version>): string {
  if (l.kind === "text") return `Text: ${l.text.slice(0, 24) || "(empty)"}`;
  const v = l.version_id ? versions.get(l.version_id) : undefined;
  return v ? `Art v${v.number}` : "Art";
}

function defaultArt(v: Version, w: number, h: number): ArrLayer {
  const aspect = v.width && v.height ? v.width / v.height : 1;
  let lw = w * 0.9;
  let lh = lw / aspect;
  if (lh > h * 0.9) {
    lh = h * 0.9;
    lw = lh * aspect;
  }
  return { id: uid(), kind: "art", version_id: v.id, x: w / 2, y: lh / 2 + Math.min(0.5, (h - lh) / 2), w: lw, h: lh, rotation: 0, lock_aspect: true, text: "", font: "Arial Black", color: "#ffffff", bold: false, italic: false };
}

async function loadImages(layers: ArrLayer[], versions: Map<string, Version>): Promise<Map<string, HTMLImageElement>> {
  const out = new Map<string, HTMLImageElement>();
  for (const l of layers) {
    if (l.kind !== "art" || !l.version_id || out.has(l.version_id)) continue;
    const v = versions.get(l.version_id);
    if (!v) continue;
    const img = new Image();
    img.src = assetUrl(v.image);
    await img.decode();
    out.set(l.version_id, img);
  }
  return out;
}

function drawLayers(c: CanvasRenderingContext2D, layers: ArrLayer[], imgs: Map<string, HTMLImageElement>, scale: number, ink: ArtColor, swap: boolean) {
  for (const l of layers) {
    c.save();
    c.translate(l.x * scale, l.y * scale);
    c.rotate((l.rotation * Math.PI) / 180);
    if (l.kind === "art") {
      const img = l.version_id ? imgs.get(l.version_id) : undefined;
      if (img) c.drawImage(inkedImage(img, ink, swap), (-l.w / 2) * scale, (-l.h / 2) * scale, l.w * scale, l.h * scale);
    } else {
      c.fillStyle = inkedColor(l.color, ink);
      c.font = fontCss(l, l.h * scale);
      c.textAlign = "center";
      c.textBaseline = "middle";
      c.fillText(l.text, 0, 0);
    }
    c.restore();
  }
}

export function Arranger({
  design,
  products,
  version,
  existing,
  onSaved,
  onDirty,
}: {
  design: Design;
  products: ProductInfo[];
  version: Version;
  existing: Arrangement | null;
  onSaved: (d: Design, arrangementId: string) => void;
  onDirty?: (dirty: boolean) => void;
}) {
  const { operator } = useOperator();
  const act = useAction();
  const versions = useMemo(() => new Map(design.versions.map((v) => [v.id, v])), [design.versions]);
  const accepted = design.versions.filter((v) => v.state === "accepted" && v.status !== "quarantined");
  const [productKey, setProductKey] = useState<ProductKey>(existing?.product ?? "tee_back");
  const product = products.find((p) => p.key === productKey) ?? products[0]!;
  const area = existing && existing.product === productKey ? existing.print_area : { width_in: product.width_in, height_in: product.height_in };
  const scene = sceneFor({ ...product, width_in: area.width_in, height_in: area.height_in });
  const initial = useMemo(
    () => (existing && existing.product === productKey ? existing.layers : [defaultArt(version, area.width_in, area.height_in)]),
    [existing?.id, productKey, version.id],
  );
  const [layers, setLayers] = useState<ArrLayer[]>(initial);
  const [sel, setSel] = useState<string | null>(initial[0]?.id ?? null);
  const reopened = existing && existing.product === productKey ? existing : null;
  const [color, setColor] = useState(reopened?.product_color ?? scene.colors[0]!.hex);
  const [ink, setInk] = useState<ArtColor>(reopened?.art_color ?? "original");
  const [swap, setSwap] = useState<boolean>(reopened?.art_color_swap ?? false);
  const [inked, setInked] = useState<Record<string, string>>({});
  const [name, setName] = useState(existing?.name ?? `${design.title}: ${product.name.toLowerCase()} ${product.placement}`);
  const [guides, setGuides] = useState<{ v: boolean; h: boolean }>({ v: false, h: false });
  const history = useRef<ArrLayer[][]>([]);
  const future = useRef<ArrLayer[][]>([]);
  const [, bump] = useState(0);
  const svgRef = useRef<SVGSVGElement>(null);
  const drag = useRef<null | { mode: "move" | "resize" | "rotate"; id: string; start: { x: number; y: number }; layer: ArrLayer }>(null);

  useEffect(() => {
    setLayers(initial);
    setSel(initial[0]?.id ?? null);
    history.current = [];
    future.current = [];
    setColor(reopened?.product_color ?? sceneFor(product).colors[0]!.hex);
    setInk(reopened?.art_color ?? "original");
    setSwap(reopened?.art_color_swap ?? false);
    if (!existing) setName(`${design.title}: ${product.name.toLowerCase()} ${product.placement}`);
  }, [initial]);

  const startColor = reopened?.product_color ?? scene.colors[0]!.hex;
  const dirty = layers !== initial || color !== startColor || ink !== (reopened?.art_color ?? "original") || swap !== (reopened?.art_color_swap ?? false) || productKey !== (existing?.product ?? "tee_back");
  useEffect(() => onDirty?.(dirty), [dirty]);
  useEffect(() => () => onDirty?.(false), []);

  // the art as it prints in the chosen Artwork Color, for the editing stage
  useEffect(() => {
    if (ink === "original") return;
    let live = true;
    void loadImages(layers, versions).then((imgs) => {
      for (const [vid, img] of imgs) {
        const key = `${vid}:${ink}:${swap ? 1 : 0}`;
        if (live && !inked[key]) setInked((m) => ({ ...m, [key]: inkedPreviewUrl(img, ink, swap) }));
      }
    });
    return () => {
      live = false;
    };
  }, [ink, swap, layers, versions]);

  const selected = layers.find((l) => l.id === sel) ?? null;
  const W = area.width_in;
  const H = area.height_in;

  const remember = () => {
    history.current = [...history.current.slice(-59), layers];
    future.current = [];
    bump((n) => n + 1);
  };
  const commit = (next: ArrLayer[]) => {
    remember();
    setLayers(next);
  };
  const patch = (id: string, p: Partial<ArrLayer>, record = true) => {
    const next = layers.map((l) => {
      if (l.id !== id) return l;
      const m = { ...l, ...p };
      return m.kind === "text" ? { ...m, w: textWidth(m) } : m;
    });
    if (record) commit(next);
    else setLayers(next);
  };
  const undo = () => {
    const prev = history.current.pop();
    if (!prev) return;
    future.current = [layers, ...future.current];
    setLayers(prev);
    bump((n) => n + 1);
  };
  const redo = () => {
    const [next, ...rest] = future.current;
    if (!next) return;
    future.current = rest;
    history.current = [...history.current, layers];
    setLayers(next);
    bump((n) => n + 1);
  };
  const reset = () => commit(initial.length ? initial : [defaultArt(version, W, H)]);

  const toArea = (e: React.PointerEvent) => {
    const svg = svgRef.current!;
    const pt = svg.createSVGPoint();
    pt.x = e.clientX;
    pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM()!.inverse());
    return { x: p.x - scene.ox, y: p.y - scene.oy };
  };
  const startDrag = (e: React.PointerEvent, mode: "move" | "resize" | "rotate", l: ArrLayer) => {
    e.stopPropagation();
    (e.target as Element).setPointerCapture?.(e.pointerId);
    setSel(l.id);
    remember();
    drag.current = { mode, id: l.id, start: toArea(e), layer: l };
  };
  const onMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const p = toArea(e);
    const l0 = d.layer;
    if (d.mode === "move") {
      let x = l0.x + (p.x - d.start.x);
      let y = l0.y + (p.y - d.start.y);
      const v = Math.abs(x - W / 2) < SNAP_IN;
      const h = Math.abs(y - H / 2) < SNAP_IN;
      if (v) x = W / 2;
      if (h) y = H / 2;
      setGuides({ v, h });
      setLayers((ls) => ls.map((l) => (l.id === d.id ? { ...l, x, y } : l)));
    } else if (d.mode === "rotate") {
      let deg = (Math.atan2(p.y - l0.y, p.x - l0.x) * 180) / Math.PI + 90;
      if (deg > 180) deg -= 360;
      for (const s of [-180, -90, 0, 90, 180]) if (Math.abs(deg - s) < 4) deg = s;
      setLayers((ls) => ls.map((l) => (l.id === d.id ? { ...l, rotation: Math.round(deg * 10) / 10 } : l)));
    } else {
      const r = (-l0.rotation * Math.PI) / 180;
      const local = (q: { x: number; y: number }) => ({
        x: (q.x - l0.x) * Math.cos(r) - (q.y - l0.y) * Math.sin(r),
        y: (q.x - l0.x) * Math.sin(r) + (q.y - l0.y) * Math.cos(r),
      });
      const a = local(d.start);
      const b = local(p);
      const lock = l0.kind === "text" || l0.lock_aspect;
      let w: number;
      let h: number;
      if (lock) {
        const f = Math.max(0.05, Math.hypot(b.x, b.y) / Math.max(0.01, Math.hypot(a.x, a.y)));
        w = l0.w * f;
        h = l0.h * f;
      } else {
        w = Math.max(0.2, Math.abs(b.x) * 2);
        h = Math.max(0.2, Math.abs(b.y) * 2);
      }
      setLayers((ls) => ls.map((l) => (l.id === d.id ? (l.kind === "text" ? { ...l, h, w: textWidth({ ...l, h }) } : { ...l, w, h }) : l)));
    }
  };
  const endDrag = () => {
    drag.current = null;
    setGuides({ v: false, h: false });
  };

  const addText = () => {
    const l: ArrLayer = { id: uid(), kind: "text", x: W / 2, y: H * 0.9, w: 1, h: Math.max(0.3, H * 0.07), rotation: 0, lock_aspect: true, text: "YOUR TEXT", font: "Arial Black", color: color === "#f4f4f2" || color === "#e9e2d2" ? "#141414" : "#ffffff", bold: false, italic: false };
    l.w = textWidth(l);
    commit([...layers, l]);
    setSel(l.id);
  };
  const addArt = (v: Version) => {
    const l = defaultArt(v, W, H);
    commit([...layers, l]);
    setSel(l.id);
  };
  const remove = (id: string) => {
    commit(layers.filter((l) => l.id !== id));
    setSel(null);
  };
  const reorder = (id: string, dir: -1 | 1) => {
    const i = layers.findIndex((l) => l.id === id);
    const j = i + dir;
    if (j < 0 || j >= layers.length) return;
    const next = [...layers];
    [next[i], next[j]] = [next[j]!, next[i]!];
    commit(next);
  };

  const warnings = useMemo(() => {
    const out: string[] = [];
    for (const l of layers) {
      const outside = corners(l).some((c) => c.x < -0.01 || c.y < -0.01 || c.x > W + 0.01 || c.y > H + 0.01);
      if (outside) out.push(`${layerName(l, versions)} extends outside the print area.`);
      if (l.kind === "art" && l.version_id) {
        const v = versions.get(l.version_id);
        if (v?.width) {
          const dpi = Math.round(v.width / l.w);
          if (dpi < 150) out.push(`${layerName(l, versions)} prints at about ${dpi} dpi at this size (enlarged); it may look soft.`);
        }
      }
    }
    return out;
  }, [layers, W, H]);
  const outsideIds = new Set(layers.filter((l) => corners(l).some((c) => c.x < -0.01 || c.y < -0.01 || c.x > W + 0.01 || c.y > H + 0.01)).map((l) => l.id));

  const onKey = (e: React.KeyboardEvent) => {
    const tag = (e.target as HTMLElement).tagName;
    if (!selected || tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target as HTMLElement).isContentEditable) return;
    const step = e.shiftKey ? 0.5 : 0.05;
    const moves: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    const mv = moves[e.key];
    if (mv) {
      e.preventDefault();
      patch(selected.id, { x: selected.x + mv[0], y: selected.y + mv[1] });
    } else if (e.key === "Delete" || e.key === "Backspace") {
      remove(selected.id);
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      if (e.shiftKey) redo();
      else undo();
    }
  };

  const save = (asNew: boolean) =>
    act.run(async () => {
      const imgs = await loadImages(layers, versions);
      await document.fonts?.ready;
      const prod = document.createElement("canvas");
      prod.width = Math.round(W * DPI);
      prod.height = Math.round(H * DPI);
      drawLayers(prod.getContext("2d")!, layers, imgs, DPI, ink, swap);
      const px = 40;
      const mock = document.createElement("canvas");
      mock.width = Math.round(scene.w * px);
      mock.height = Math.round(scene.h * px);
      const mc = mock.getContext("2d")!;
      mc.fillStyle = "#d9d6cf";
      mc.fillRect(0, 0, mock.width, mock.height);
      mc.save();
      mc.scale(px, px);
      mc.fillStyle = color;
      mc.fill(new Path2D(scene.path));
      if (scene.extra) mc.fill(new Path2D(scene.extra));
      mc.restore();
      mc.save();
      mc.translate(scene.ox * px, scene.oy * px);
      // Show only what prints: clip to the print area, like the print file.
      mc.beginPath();
      mc.rect(0, 0, W * px, H * px);
      mc.clip();
      drawLayers(mc, layers, imgs, px, ink, swap);
      mc.restore();
      const body = {
        actor: operator,
        product: productKey,
        name,
        print_area: { width_in: W, height_in: H },
        product_color: color,
        art_color: ink,
        art_color_swap: swap,
        layers,
        warnings,
        production_png: prod.toDataURL("image/png"),
        mockup_png: mock.toDataURL("image/png"),
      };
      const r =
        existing && !asNew && existing.product === productKey
          ? await send<{ id: string; design: Design }>("PUT", `/studio/arrangements/${existing.id}`, body)
          : await send<{ id: string; design: Design }>("POST", `/studio/designs/${design.id}/arrangements`, body);
      onSaved(r.design, r.id);
    });

  const handle = 0.12 * Math.max(1, scene.w / 12);
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]" onKeyDown={onKey} tabIndex={-1}>
      <Card
        title="Place on product"
        right={
          <div className="flex flex-wrap items-center gap-1">
            <Button small tone="ghost" disabled={history.current.length === 0} onClick={undo}>
              Undo
            </Button>
            <Button small tone="ghost" disabled={future.current.length === 0} onClick={redo}>
              Redo
            </Button>
            <Button small tone="ghost" onClick={reset} title="Back to where this layout started">
              Reset
            </Button>
          </div>
        }
      >
        <div className="mb-2 flex flex-wrap items-center gap-1">
          {products.map((p) => (
            <button
              key={p.key}
              onClick={() => setProductKey(p.key)}
              aria-pressed={p.key === productKey}
              disabled={Boolean(existing) && existing!.product !== p.key && false}
              className={cx("rounded-md border px-2.5 py-1.5 text-xs font-semibold", p.key === productKey ? "border-gold bg-coal text-gold" : "border-line hover:border-gold/60")}
            >
              {p.name} {p.placement}
            </button>
          ))}
          <span className="ml-2 flex items-center gap-1" aria-label="Product colour">
            {scene.colors.map((c) => (
              <button key={c.hex} title={c.name} aria-label={c.name} onClick={() => setColor(c.hex)} className={cx("h-5 w-5 rounded-full border", c.hex === color ? "border-gold ring-1 ring-gold" : "border-line")} style={{ background: c.hex }} />
            ))}
          </span>
          <label className="ml-2 flex items-center gap-1 text-xs text-mute">
            Artwork color
            <select className={cx(input, "py-1 text-xs")} value={ink} onChange={(e) => setInk(e.target.value as ArtColor)} aria-label="Artwork color" data-testid="arranger-ink">
              {ART_COLORS.map((c) => (
                <option key={c.key} value={c.key} title={c.hint}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
          {(ink === "black_ink" || ink === "white_ink") && (
            <label className="flex items-center gap-1 text-xs text-mute" title="Put the ink on the other tone of shaded art">
              <input type="checkbox" checked={swap} onChange={(e) => setSwap(e.target.checked)} aria-label="Ink on the other tone" />
              ink on {inkTarget(ink, !swap)} instead
            </label>
          )}
        </div>
        <div className="mb-2 flex flex-wrap items-center gap-1">
          <Button small tone="gold" onClick={addText}>
            Add text
          </Button>
          <Button small disabled={!selected} onClick={() => selected && patch(selected.id, { x: W / 2 })} title="Centre the selected layer left to right">
            Center left–right
          </Button>
          <Button small disabled={!selected} onClick={() => selected && patch(selected.id, { y: H / 2 })} title="Centre the selected layer top to bottom">
            Center top–bottom
          </Button>
          <Button small disabled={!selected} onClick={() => selected && patch(selected.id, { y: (selected.h / 2) })} title="Move the selected layer to the top of the print area">
            Align top
          </Button>
        </div>
        <svg
          ref={svgRef}
          viewBox={`0 0 ${scene.w} ${scene.h}`}
          className="w-full rounded-md bg-[#d9d6cf]"
          style={{ touchAction: "none", maxHeight: "70vh" }}
          onPointerMove={onMove}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
          onPointerDown={() => setSel(null)}
          data-testid="arranger-stage"
        >
          <path d={scene.path} fill={color} stroke="#00000033" strokeWidth={0.04} />
          {scene.extra && <path d={scene.extra} fill={color} stroke="#00000033" strokeWidth={0.04} />}
          <g transform={`translate(${scene.ox} ${scene.oy})`}>
            <rect x={0} y={0} width={W} height={H} fill="none" stroke={warnings.some((w) => w.includes("outside")) ? "#e5484d" : "#c9a227"} strokeWidth={0.04} strokeDasharray="0.25 0.15" data-testid="print-area" />
            {guides.v && <line x1={W / 2} y1={-0.5} x2={W / 2} y2={H + 0.5} stroke="#c9a227" strokeWidth={0.03} />}
            {guides.h && <line x1={-0.5} y1={H / 2} x2={W + 0.5} y2={H / 2} stroke="#c9a227" strokeWidth={0.03} />}
            {layers.map((l) => {
              const v = l.version_id ? versions.get(l.version_id) : undefined;
              return (
                <g key={l.id} transform={`translate(${l.x} ${l.y}) rotate(${l.rotation})`} onPointerDown={(e) => startDrag(e, "move", l)} style={{ cursor: "move" }} data-testid={`layer-${l.kind}`} data-layer={l.id}>
                  {l.kind === "art" && v ? (
                    <image href={ink === "original" ? assetUrl(v.image) : inked[`${v.id}:${ink}:${swap ? 1 : 0}`] ?? assetUrl(v.image)} x={-l.w / 2} y={-l.h / 2} width={l.w} height={l.h} preserveAspectRatio="none" />
                  ) : (
                    <text x={0} y={0} textAnchor="middle" dominantBaseline="central" fontFamily={`"${l.font}"`} fontWeight={l.bold ? "bold" : "normal"} fontStyle={l.italic ? "italic" : "normal"} fontSize={l.h} fill={inkedColor(l.color, ink)} style={{ whiteSpace: "pre" }}>
                      {l.text}
                    </text>
                  )}
                  <rect x={-l.w / 2} y={-l.h / 2} width={l.w} height={l.h} fill="transparent" stroke={outsideIds.has(l.id) ? "#e5484d" : l.id === sel ? "#c9a227" : "transparent"} strokeWidth={0.03} />
                  {l.id === sel && (
                    <>
                      {(
                        [
                          [-1, -1],
                          [1, -1],
                          [1, 1],
                          [-1, 1],
                        ] as [number, number][]
                      ).map(([sx, sy]) => (
                        <rect
                          key={`${sx}${sy}`}
                          x={(sx * l.w) / 2 - handle / 2}
                          y={(sy * l.h) / 2 - handle / 2}
                          width={handle}
                          height={handle}
                          fill="#c9a227"
                          stroke="#141414"
                          strokeWidth={0.02}
                          style={{ cursor: "nwse-resize" }}
                          onPointerDown={(e) => startDrag(e, "resize", l)}
                          data-testid="resize-handle"
                        />
                      ))}
                      <line x1={0} y1={-l.h / 2} x2={0} y2={-l.h / 2 - handle * 3} stroke="#c9a227" strokeWidth={0.02} />
                      <circle cx={0} cy={-l.h / 2 - handle * 3} r={handle * 0.7} fill="#c9a227" stroke="#141414" strokeWidth={0.02} style={{ cursor: "grab" }} onPointerDown={(e) => startDrag(e, "rotate", l)} data-testid="rotate-handle" />
                    </>
                  )}
                </g>
              );
            })}
          </g>
        </svg>
        <p className="mt-2 text-xs text-mute">
          Drag to move. Drag a corner to resize, the round handle to rotate. Arrow keys nudge. {scene.note} Print area {W} × {H} in ({product.area_evidence}).
        </p>
        {warnings.length > 0 && (
          <ul className="mt-2 space-y-1 text-xs text-warn" data-testid="arranger-warnings">
            {warnings.map((w) => (
              <li key={w}>⚠ {w}</li>
            ))}
          </ul>
        )}
      </Card>

      <div className="space-y-3">
        <Card title="Layers">
          <ul className="space-y-1 text-xs">
            {[...layers].reverse().map((l) => (
              <li key={l.id} className={cx("flex items-center gap-1 rounded-md border p-1.5", l.id === sel ? "border-gold bg-coal" : "border-line")}>
                <button className="min-w-0 flex-1 truncate text-left" onClick={() => setSel(l.id)}>
                  {layerName(l, versions)}
                </button>
                {outsideIds.has(l.id) && <Badge tone="warn">outside</Badge>}
                <button className="px-1 text-mute hover:text-gold" title="Bring forward" onClick={() => reorder(l.id, 1)}>
                  ↑
                </button>
                <button className="px-1 text-mute hover:text-gold" title="Send back" onClick={() => reorder(l.id, -1)}>
                  ↓
                </button>
                <button className="px-1 text-mute hover:text-bad" title="Remove" onClick={() => remove(l.id)}>
                  ✕
                </button>
              </li>
            ))}
          </ul>
          {accepted.length > 0 && (
            <label className="mt-2 flex items-center gap-2 text-xs text-mute">
              Add art
              <select className={input} value="" onChange={(e) => { const v = versions.get(e.target.value); if (v) addArt(v); }}>
                <option value="">choose a version…</option>
                {accepted.map((v) => (
                  <option key={v.id} value={v.id}>
                    v{v.number} {v.label}
                  </option>
                ))}
              </select>
            </label>
          )}
        </Card>

        {selected?.kind === "text" && (
          <Card title="Text">
            <label className="block text-xs text-mute">
              Wording
              <input
                className={cx(input, "mt-1 w-full")}
                value={selected.text}
                aria-label="Wording"
                onFocus={remember}
                onChange={(e) => patch(selected.id, { text: e.target.value }, false)}
              />
            </label>
            <div className="mt-2 grid grid-cols-[1fr_auto] gap-2">
              <label className="text-xs text-mute">
                Font
                <select className={cx(input, "mt-1 w-full")} value={selected.font} onChange={(e) => patch(selected.id, { font: e.target.value })} aria-label="Font">
                  {FONTS.map((f) => (
                    <option key={f} value={f} style={{ fontFamily: f }}>
                      {f}
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-xs text-mute">
                Colour
                <input type="color" className="mt-1 block h-8 w-12 rounded border border-line bg-ink" value={selected.color} onChange={(e) => patch(selected.id, { color: e.target.value })} aria-label="Text colour" />
              </label>
            </div>
            <div className="mt-2 flex gap-1">
              <Button small tone={selected.bold ? "gold" : "plain"} onClick={() => patch(selected.id, { bold: !selected.bold })}>
                Bold
              </Button>
              <Button small tone={selected.italic ? "gold" : "plain"} onClick={() => patch(selected.id, { italic: !selected.italic })}>
                Italic
              </Button>
            </div>
            <p className="mt-2 text-[11px] text-mute">Lettering that is part of the artwork itself is changed with Edit artwork → Select area.</p>
          </Card>
        )}

        {selected && (
          <details className="rounded-lg border border-line bg-panel p-3 text-xs">
            <summary className="cursor-pointer text-mute hover:text-gold">Exact position and size</summary>
            <div className="mt-2 grid grid-cols-2 gap-2">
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
                    onChange={(e) => {
                      // An empty box while retyping is not a size of 0.
                      if (e.target.value.trim() === "") return;
                      const n = Number(e.target.value);
                      if (!Number.isFinite(n)) return;
                      if ((k === "w" || k === "h") && n <= 0) return;
                      if ((k === "w" || k === "h") && selected.kind === "art" && selected.lock_aspect) {
                        const f = n / selected[k];
                        patch(selected.id, { w: selected.w * f, h: selected.h * f });
                      } else patch(selected.id, { [k]: n } as Partial<ArrLayer>);
                    }}
                  />
                </label>
              ))}
              {selected.kind === "art" && (
                <label className="col-span-2 flex items-center gap-2 text-mute">
                  <input type="checkbox" checked={selected.lock_aspect} onChange={(e) => patch(selected.id, { lock_aspect: e.target.checked })} /> Keep proportions
                </label>
              )}
            </div>
          </details>
        )}

        <Card title="Save">
          <label className="block text-xs text-mute">
            Layout name
            <input className={cx(input, "mt-1 w-full")} value={name} onChange={(e) => setName(e.target.value)} aria-label="Layout name" />
          </label>
          <ErrorBox error={act.error} />
          <div className="mt-3 flex flex-wrap gap-2">
            <Button tone="gold" disabled={!operator || act.busy || !name.trim() || !layers.some((l) => l.kind === "art")} onClick={() => void save(false)}>
              {act.busy ? "Saving…" : existing && existing.product === productKey ? "Save changes" : "Save layout"}
            </Button>
            {existing && existing.product === productKey && (
              <Button tone="ghost" disabled={!operator || act.busy} onClick={() => void save(true)}>
                Save as new layout
              </Button>
            )}
          </div>
          <p className="mt-2 text-[11px] text-mute">
            Saves the print file ({Math.round(W * DPI)} × {Math.round(H * DPI)} px, {DPI} dpi, transparent) and a product picture. The artwork stays as it is and can go on other products.
          </p>
        </Card>
      </div>
    </div>
  );
}
