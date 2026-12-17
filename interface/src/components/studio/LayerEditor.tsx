"use client";

/** Layered artwork editor (ADR 0028), built on Fabric.js.
 *
 *  The artwork is one image layer on a document the size of the art. Click any layer to
 *  drag, resize or rotate it; proportions are locked unless "Unlock proportions" is on,
 *  which adds side handles to stretch width and height on their own. Add typed text, SVG
 *  shapes and transparent images; the Layers list reorders, hides, locks, renames and
 *  groups them. Lasso → Cut to new layer lifts part of flat art onto its own layer and
 *  fills the gap it leaves. Saving keeps the editable layers (reopen any time) and adds the
 *  flattened, transparent result as a new version, ready for a product or for the front
 *  or back of the shirt. Earlier versions and the source artwork are never changed. */

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type * as F from "fabric";
import { assetUrl, get, send } from "@/lib/api";
import { useAction, useOperator } from "@/lib/hooks";
import { Badge, Button, Card, ErrorBox, cx, input } from "@/components/ui";
import { GAP_LABEL, cutOut, fillGap, fromStored, toStored, type CutResult, type GapFill, type Pt } from "@/lib/layers";
import type { Design, LayeredDoc, Version } from "@/lib/studio";

type Fabric = typeof import("fabric");
type Obj = F.FabricObject & {
  layerId?: string;
  layerName?: string;
  layerSource?: string;
  lockRatio?: boolean;
  layerLocked?: boolean;
  /** The design artwork these pixels came from (kept through cut-outs, for rights). */
  layerArt?: string;
  /** Pixels from an uploaded file (kept through cut-outs, so rights review still applies). */
  layerUpload?: boolean;
};

const PROPS = ["layerId", "layerName", "layerSource", "lockRatio", "layerLocked", "layerArt", "layerUpload"];
const FONTS = ["Impact", "Arial Black", "Arial", "Georgia", "Times New Roman", "Courier New", "Trebuchet MS", "Verdana"];
const MAX_HISTORY = 40;
const uid = () => Math.random().toString(36).slice(2, 10);

function kindOf(o: Obj): string {
  const t = (o.type ?? "").toLowerCase();
  if (t === "i-text" || t === "itext" || t === "text" || t === "textbox") return "text";
  if (t === "image") return o.layerSource === "cut" ? "cut-out" : "image";
  if (t === "group") return o.layerSource === "upload" ? "svg" : "group";
  return "shape";
}

function isText(o: F.FabricObject | null | undefined): o is F.IText {
  const t = (o?.type ?? "").toLowerCase();
  return t === "i-text" || t === "itext" || t === "textbox" || t === "text";
}

/** Locked proportions: corner handles only (always uniform). Unlocked: side handles too. */
function applyRules(o: Obj) {
  const locked = o.lockRatio !== false;
  o.setControlsVisibility({ ml: !locked, mr: !locked, mt: !locked, mb: !locked });
  // Clear parts of an image (a cut-out's surroundings) don't catch clicks meant for the
  // layer underneath.
  if ((o.type ?? "").toLowerCase() === "image") o.perPixelTargetFind = true;
  o.lockSkewingX = true;
  o.lockSkewingY = true;
  const hold = Boolean(o.layerLocked);
  o.selectable = !hold;
  o.evented = !hold;
  o.lockMovementX = hold;
  o.lockMovementY = hold;
  o.cornerColor = "#c9a227";
  o.borderColor = "#c9a227";
  o.cornerStrokeColor = "#141414";
  o.transparentCorners = false;
  o.cornerSize = 11;
}

export function LayerEditor({
  design,
  version,
  docId,
  onSaved,
  onOpen,
  onPlace,
}: {
  design: Design;
  version: Version;
  docId: string | null;
  onSaved: (d: Design, versionId: string, docId: string) => void;
  onOpen: (docId: string | null) => void;
  onPlace: () => void;
}) {
  const { operator } = useOperator();
  const act = useAction();
  const wrapRef = useRef<HTMLDivElement>(null);
  const elRef = useRef<HTMLCanvasElement>(null);
  const fcRef = useRef<F.Canvas | null>(null);
  const fabRef = useRef<Fabric | null>(null);
  const [ready, setReady] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [doc, setDoc] = useState<{ w: number; h: number } | null>(null);
  const zoomRef = useRef(1);
  const [, setTick] = useState(0);
  const refresh = useCallback(() => setTick((n) => n + 1), []);
  const [selIds, setSelIds] = useState<string[]>([]);
  const [tool, setTool] = useState<"select" | "lasso">("select");
  const lassoPts = useRef<Pt[]>([]);
  const lassoLine = useRef<F.Polyline | null>(null);
  const lassoTarget = useRef<F.FabricImage | null>(null);
  const [cut, setCut] = useState<{ res: CutResult; img: F.FabricImage } | null>(null);
  const [gap, setGap] = useState<GapFill>("smart");
  const [gapColor, setGapColor] = useState("#000000");
  const [preview, setPreview] = useState<{ cut: string; rest: string } | null>(null);
  const history = useRef<string[]>([]);
  const future = useRef<string[]>([]);
  const restoring = useRef(false);
  const [dirty, setDirty] = useState(false);
  const [name, setName] = useState(`Layers from v${version.number}`);
  const [savedVersion, setSavedVersion] = useState<string | null>(null);
  const justSaved = useRef<string | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [hint, setHint] = useState<string | null>(null);
  const fileImg = useRef<HTMLInputElement>(null);
  const fileSvg = useRef<HTMLInputElement>(null);
  const savedDocs = design.layered ?? [];
  const current = savedDocs.find((d) => d.id === docId) ?? null;

  const objects = (): Obj[] => (fcRef.current?.getObjects() as Obj[]) ?? [];
  const byId = (id: string) => objects().find((o) => o.layerId === id) ?? null;
  const selected = selIds.length === 1 ? byId(selIds[0]!) : null;

  const snapshot = () => JSON.stringify(fcRef.current!.toObject(PROPS));
  const record = () => {
    if (restoring.current || !fcRef.current) return;
    history.current = [...history.current.slice(-(MAX_HISTORY - 1)), snapshot()];
    future.current = [];
    setDirty(true);
    refresh();
  };

  const fit = useCallback(() => {
    const fc = fcRef.current;
    const wrap = wrapRef.current;
    if (!fc || !wrap || !doc) return;
    const maxW = wrap.clientWidth || 800;
    const maxH = Math.max(320, window.innerHeight * 0.7);
    const z = Math.min(maxW / doc.w, maxH / doc.h, 4);
    zoomRef.current = z;
    fc.setDimensions({ width: Math.round(doc.w * z), height: Math.round(doc.h * z) });
    fc.setZoom(z);
    fc.requestRenderAll();
  }, [doc]);

  const prepare = (o: Obj, extra?: Partial<Obj>) => {
    Object.assign(o, extra);
    if (!o.layerId) o.layerId = uid();
    if (o.lockRatio === undefined) o.lockRatio = true;
    if (o.layerSource === "upload") o.layerUpload = true;
    applyRules(o);
    return o;
  };

  const syncSelection = () => {
    const fc = fcRef.current;
    if (!fc) return;
    const active = fc.getActiveObjects() as Obj[];
    setSelIds(active.map((o) => o.layerId!).filter(Boolean));
    const one = active.length === 1 ? active[0] : null;
    // Shift frees the proportions only when they are unlocked for this layer.
    fc.uniScaleKey = one && one.lockRatio === false ? "shiftKey" : null;
  };

  // ---- set up Fabric and load the document --------------------------------------------------
  useEffect(() => {
    let disposed = false;
    let fc: F.Canvas | null = null;
    // A fresh document (reopened, or reloaded after a save): only the save note carries on.
    setSavedVersion(justSaved.current);
    justSaved.current = null;
    setDirty(false);
    setCut(null);
    setTool("select");
    setSelIds([]);
    setReady(false);
    void (async () => {
      try {
        const fabric = await import("fabric");
        if (disposed || !elRef.current) return;
        fabRef.current = fabric;
        fc = new fabric.Canvas(elRef.current, { preserveObjectStacking: true, uniformScaling: true, uniScaleKey: null, backgroundColor: "", targetFindTolerance: 4 });
        fcRef.current = fc;
        let size: { w: number; h: number };
        if (docId) {
          const saved = await get<LayeredDoc & { document: Record<string, unknown> }>(`/studio/layered/${docId}`);
          size = { w: saved.width, h: saved.height };
          setName(saved.name);
          await fc.loadFromJSON(fromStored(saved.document) as Record<string, unknown>);
        } else {
          size = { w: version.width ?? 1024, h: version.height ?? 1024 };
          const img = await fabric.FabricImage.fromURL(assetUrl(version.image));
          img.set({ left: size.w / 2, top: size.h / 2, originX: "center", originY: "center" });
          prepare(img as Obj, { layerName: `Artwork v${version.number}`, layerSource: "artwork", layerArt: version.artwork_id });
          fc.add(img);
        }
        if (disposed) return;
        for (const o of fc.getObjects() as Obj[]) prepare(o);
        setDoc(size);
        history.current = [snapshot()];
        future.current = [];
        fc.on("selection:created", syncSelection);
        fc.on("selection:updated", syncSelection);
        fc.on("selection:cleared", syncSelection);
        fc.on("object:modified", record);
        fc.on("text:changed", () => setDirty(true));
        fc.on("text:editing:exited", record);
        setReady(true);
      } catch (e) {
        setLoadError(e instanceof Error ? e.message : String(e));
      }
    })();
    return () => {
      disposed = true;
      void fc?.dispose();
      fcRef.current = null;
    };
  }, [docId, version.id]);

  useEffect(() => {
    fit();
    const wrap = wrapRef.current;
    if (!wrap) return;
    const ro = new ResizeObserver(() => fit());
    ro.observe(wrap);
    return () => ro.disconnect();
  }, [fit, ready]);

  // ---- history -----------------------------------------------------------------------------
  const restore = async (json: string) => {
    const fc = fcRef.current!;
    restoring.current = true;
    fc.discardActiveObject();
    await fc.loadFromJSON(JSON.parse(json));
    for (const o of fc.getObjects() as Obj[]) prepare(o);
    fc.requestRenderAll();
    restoring.current = false;
    setSelIds([]);
    setDirty(true);
    refresh();
  };
  const undo = async () => {
    if (history.current.length < 2) return;
    const now = history.current.pop()!;
    future.current = [now, ...future.current];
    await restore(history.current.at(-1)!);
  };
  const redo = async () => {
    const [next, ...rest] = future.current;
    if (!next) return;
    future.current = rest;
    history.current = [...history.current, next];
    await restore(next);
  };

  // ---- adding layers -----------------------------------------------------------------------
  const place = (o: Obj, name: string, source: string, frac = 0.5) => {
    const fc = fcRef.current!;
    if (!doc) return;
    const s = Math.min((doc.w * frac) / (o.width || 1), (doc.h * frac) / (o.height || 1), 1e3);
    o.set({ left: doc.w / 2, top: doc.h / 2, originX: "center", originY: "center", scaleX: s, scaleY: s });
    prepare(o, { layerName: name, layerSource: source });
    fc.add(o);
    fc.setActiveObject(o);
    syncSelection();
    record();
  };
  /** Keep text no wider than the artwork, so its side handles stay within reach. */
  const fitWidth = (o: Obj) => {
    if (!doc) return;
    const max = doc.w * 0.9;
    const w = o.getScaledWidth();
    if (w <= max) return;
    const k = max / w;
    o.set({ scaleX: (o.scaleX ?? 1) * k, scaleY: (o.scaleY ?? 1) * k });
  };
  const addText = () => {
    const fabric = fabRef.current!;
    if (!doc) return;
    const t = new fabric.IText("YOUR TEXT", { fontFamily: "Arial Black", fontSize: Math.round(Math.min(doc.w, doc.h) * 0.08), fill: "#ffffff", stroke: "#141414", strokeWidth: 0, paintFirst: "stroke" });
    t.set({ left: doc.w / 2, top: doc.h * 0.85, originX: "center", originY: "center" });
    prepare(t as Obj, { layerName: "Text", layerSource: "text" });
    fcRef.current!.add(t);
    fcRef.current!.setActiveObject(t);
    syncSelection();
    record();
  };
  const addVersion = async (v: Version) => {
    const img = await fabRef.current!.FabricImage.fromURL(assetUrl(v.image));
    (img as Obj).layerArt = v.artwork_id;
    place(img as Obj, `Artwork v${v.number}`, "artwork", 0.6);
  };
  const onImageFile = async (f: File) => {
    if (!/^image\/(png|jpeg|webp)$/.test(f.type)) throw new Error("Choose a PNG, JPEG or WebP image (PNG keeps transparency).");
    const url = await new Promise<string>((res, rej) => {
      const r = new FileReader();
      r.onload = () => res(String(r.result));
      r.onerror = () => rej(new Error("could not read the file"));
      r.readAsDataURL(f);
    });
    const img = await fabRef.current!.FabricImage.fromURL(url);
    place(img as Obj, f.name.replace(/\.[^.]+$/, "").slice(0, 40) || "Image", "upload");
  };
  const onSvgFile = async (f: File) => {
    const fabric = fabRef.current!;
    const text = await f.text();
    const parsed = await fabric.loadSVGFromString(text);
    const objs = parsed.objects.filter((o): o is F.FabricObject => Boolean(o));
    if (!objs.length) throw new Error("That SVG has no shapes Fabric can read.");
    const g = fabric.util.groupSVGElements(objs, parsed.options);
    place(g as Obj, f.name.replace(/\.[^.]+$/, "").slice(0, 40) || "SVG", "upload");
  };

  // ---- layer actions -----------------------------------------------------------------------
  const select = (id: string) => {
    const fc = fcRef.current!;
    const o = byId(id);
    if (!o || o.layerLocked || !o.visible) return;
    fc.setActiveObject(o);
    fc.requestRenderAll();
    syncSelection();
  };
  const toggle = (id: string, what: "visible" | "layerLocked") => {
    const fc = fcRef.current!;
    const o = byId(id);
    if (!o) return;
    if (what === "visible") o.visible = !o.visible;
    else o.layerLocked = !o.layerLocked;
    applyRules(o);
    if (fc.getActiveObjects().includes(o) && (!o.visible || o.layerLocked)) fc.discardActiveObject();
    fc.requestRenderAll();
    syncSelection();
    record();
  };
  const move = (id: string, dir: 1 | -1) => {
    const fc = fcRef.current!;
    const o = byId(id);
    if (!o) return;
    if (dir > 0) fc.bringObjectForward(o);
    else fc.sendObjectBackwards(o);
    fc.requestRenderAll();
    record();
  };
  const remove = (ids: string[]) => {
    const fc = fcRef.current!;
    const os = ids.map(byId).filter((o): o is Obj => Boolean(o));
    fc.discardActiveObject();
    fc.remove(...os);
    syncSelection();
    record();
  };
  const rename = (id: string, value: string) => {
    const o = byId(id);
    if (!o) return;
    o.layerName = value.slice(0, 60) || o.layerName;
    record();
  };
  const setRatio = (unlocked: boolean) => {
    if (!selected) return;
    selected.lockRatio = !unlocked;
    applyRules(selected);
    syncSelection();
    fcRef.current!.requestRenderAll();
    record();
  };
  const group = () => {
    const fabric = fabRef.current!;
    const fc = fcRef.current!;
    const os = fc.getActiveObjects() as Obj[];
    if (os.length < 2) return;
    const all = fc.getObjects();
    const at = Math.max(...os.map((o) => all.indexOf(o))) - os.length + 1;
    fc.discardActiveObject();
    const ordered = [...os].sort((a, b) => all.indexOf(a) - all.indexOf(b));
    fc.remove(...ordered);
    const g = new fabric.Group(ordered) as unknown as Obj;
    prepare(g, { layerName: `Group of ${ordered.length}`, layerSource: "group" });
    fc.insertAt(Math.max(0, at), g);
    fc.setActiveObject(g);
    syncSelection();
    record();
  };
  const ungroup = () => {
    const fc = fcRef.current!;
    const g = selected as unknown as F.Group | null;
    if (!g || (g.type ?? "").toLowerCase() !== "group") return;
    const at = fc.getObjects().indexOf(g);
    fc.discardActiveObject();
    const kids = g.removeAll() as Obj[];
    fc.remove(g);
    kids.forEach((k, i) => {
      prepare(k, { layerName: k.layerName ?? `Shape ${i + 1}`, layerSource: k.layerSource ?? (g as unknown as Obj).layerSource });
      fc.insertAt(at + i, k);
    });
    syncSelection();
    record();
  };
  const patchText = (p: Record<string, unknown>) => {
    if (!selected || !isText(selected)) return;
    selected.set(p);
    if ("text" in p) (selected as Obj).layerName = `Text: ${String(p.text).slice(0, 24)}`;
    if ("text" in p || "fontFamily" in p || "fontWeight" in p || "charSpacing" in p) fitWidth(selected);
    selected.setCoords();
    fcRef.current!.requestRenderAll();
    record();
  };

  // ---- lasso → cut to new layer -----------------------------------------------------------
  const startLasso = () => {
    const fc = fcRef.current!;
    const target = (selected && (selected.type ?? "").toLowerCase() === "image" ? selected : null) as F.FabricImage | null;
    const images = objects().filter((o) => (o.type ?? "").toLowerCase() === "image" && o.visible && !o.layerLocked);
    const img = target ?? (images.length === 1 ? (images[0] as unknown as F.FabricImage) : null);
    if (!img) {
      setHint("Click the image layer to cut from first (in the Layers list or on the canvas), then choose Lasso.");
      return;
    }
    lassoTarget.current = img;
    fc.discardActiveObject();
    fc.selection = false;
    fc.defaultCursor = "crosshair";
    for (const o of objects()) o.evented = false;
    fc.requestRenderAll();
    setTool("lasso");
    setHint(`Draw around the part of “${(img as Obj).layerName ?? "the image"}” to lift onto its own layer. Release to see the preview.`);
  };
  const endLasso = useCallback(() => {
    const fc = fcRef.current;
    if (!fc) return;
    fc.selection = true;
    fc.defaultCursor = "default";
    for (const o of fc.getObjects() as Obj[]) applyRules(o);
    if (lassoLine.current) fc.remove(lassoLine.current);
    lassoLine.current = null;
    lassoPts.current = [];
    setTool("select");
    fc.requestRenderAll();
  }, []);

  useEffect(() => {
    const fc = fcRef.current;
    const fabric = fabRef.current;
    if (!fc || !fabric || tool !== "lasso") return;
    let down = false;
    const onDown = (e: { e: F.TPointerEvent }) => {
      down = true;
      const p = fc.getScenePoint(e.e);
      lassoPts.current = [{ x: p.x, y: p.y }];
      const line = new fabric.Polyline([{ x: p.x, y: p.y }], { stroke: "#c9a227", strokeWidth: 2 / zoomRef.current, strokeDashArray: [6 / zoomRef.current, 4 / zoomRef.current], fill: "rgba(201,162,39,0.15)", selectable: false, evented: false, objectCaching: false, excludeFromExport: true });
      lassoLine.current = line;
      fc.add(line);
    };
    const onMove = (e: { e: F.TPointerEvent }) => {
      if (!down || !lassoLine.current) return;
      const p = fc.getScenePoint(e.e);
      const last = lassoPts.current.at(-1)!;
      if (Math.hypot(p.x - last.x, p.y - last.y) < 2 / zoomRef.current) return;
      lassoPts.current.push({ x: p.x, y: p.y });
      const line = lassoLine.current;
      line.set({ points: lassoPts.current.map((q) => ({ ...q })) });
      line.setBoundingBox(true);
      fc.requestRenderAll();
    };
    const onUp = () => {
      if (!down) return;
      down = false;
      const img = lassoTarget.current;
      const pts = lassoPts.current;
      endLasso();
      if (!img || pts.length < 3) {
        setHint("The lasso needs a loop: hold the mouse down and draw around the part.");
        return;
      }
      // Into the image's own pixels.
      const inv = fabric.util.invertTransform(img.calcTransformMatrix());
      const w = img.width;
      const h = img.height;
      const local = pts.map((p) => {
        const q = fabric.util.transformPoint(new fabric.Point(p.x, p.y), inv);
        return { x: q.x + w / 2, y: q.y + h / 2 };
      });
      const res = cutOut(img.getElement() as CanvasImageSource, w, h, local);
      if (!res) {
        setHint("Nothing visible inside that lasso. Try again over the art.");
        return;
      }
      setHint(null);
      setGapColor(res.around);
      setCut({ res, img });
    };
    fc.on("mouse:down", onDown);
    fc.on("mouse:move", onMove);
    fc.on("mouse:up", onUp);
    return () => {
      fc.off("mouse:down", onDown);
      fc.off("mouse:move", onMove);
      fc.off("mouse:up", onUp);
    };
  }, [tool, endLasso]);

  useEffect(() => {
    if (!cut) {
      setPreview(null);
      return;
    }
    const rest = fillGap(cut.res, gap, gapColor, cut.img.getElement() as CanvasImageSource);
    setPreview({ cut: cut.res.cut.toDataURL("image/png"), rest: rest.toDataURL("image/png") });
  }, [cut, gap, gapColor]);

  const applyCut = async () => {
    if (!cut || !preview) return;
    const fabric = fabRef.current!;
    const fc = fcRef.current!;
    const { img, res } = cut;
    const M = img.calcTransformMatrix();
    const center = fabric.util.transformPoint(new fabric.Point(res.box.x + res.box.w / 2 - img.width / 2, res.box.y + res.box.h / 2 - img.height / 2), M);
    await img.setSrc(preview.rest);
    (img as Obj).layerSource = (img as Obj).layerSource === "upload" ? "upload" : "edited";
    img.setCoords();
    const piece = (await fabric.FabricImage.fromURL(preview.cut)) as Obj;
    piece.set({ angle: img.angle, scaleX: img.scaleX, scaleY: img.scaleY, flipX: img.flipX, flipY: img.flipY, skewX: img.skewX, skewY: img.skewY, originX: "center", originY: "center", left: center.x, top: center.y });
    const n = objects().filter((o) => o.layerSource === "cut").length + 1;
    prepare(piece, { layerName: `Cut-out ${n}`, layerSource: "cut", layerArt: (img as Obj).layerArt, layerUpload: (img as Obj).layerUpload });
    fc.insertAt(fc.getObjects().indexOf(img) + 1, piece);
    fc.setActiveObject(piece);
    fc.requestRenderAll();
    syncSelection();
    setCut(null);
    record();
  };

  // ---- save ----------------------------------------------------------------------------------
  const flatten = (): string => {
    const fc = fcRef.current!;
    const active = fc.getActiveObject();
    fc.discardActiveObject();
    const z = zoomRef.current;
    fc.setDimensions({ width: doc!.w, height: doc!.h });
    fc.setZoom(1);
    const el = fc.toCanvasElement(1);
    fc.setDimensions({ width: Math.round(doc!.w * z), height: Math.round(doc!.h * z) });
    fc.setZoom(z);
    if (active) fc.setActiveObject(active);
    fc.requestRenderAll();
    return el.toDataURL("image/png");
  };
  const save = (asNew: boolean) =>
    act.run(async () => {
      const fc = fcRef.current!;
      if (fc.getActiveObject() && isText(fc.getActiveObject()) && (fc.getActiveObject() as F.IText).isEditing) (fc.getActiveObject() as F.IText).exitEditing();
      await document.fonts?.ready;
      const body = {
        actor: operator,
        name: name.trim(),
        width: doc!.w,
        height: doc!.h,
        document: toStored(fc.toObject(PROPS)),
        flat_png: flatten(),
      };
      const r =
        docId && !asNew
          ? await send<{ id: string; version_id: string; design: Design }>("PUT", `/studio/layered/${docId}`, body)
          : await send<{ id: string; version_id: string; design: Design }>("POST", `/studio/designs/${design.id}/layered`, { ...body, base_version_id: version.id });
      setDirty(false);
      setSavedVersion(r.version_id);
      justSaved.current = r.version_id;
      onSaved(r.design, r.version_id, r.id);
    });

  // ---- keys ------------------------------------------------------------------------------------
  const onKey = (e: React.KeyboardEvent) => {
    const fc = fcRef.current;
    const t = e.target as HTMLElement;
    if (!fc || t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT") return;
    const a = fc.getActiveObject();
    if (a && isText(a) && (a as F.IText).isEditing) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      void (e.shiftKey ? redo() : undo());
      return;
    }
    if (!a) return;
    const step = e.shiftKey ? 10 : 1;
    const moves: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    const mv = moves[e.key];
    if (mv) {
      e.preventDefault();
      a.set({ left: (a.left ?? 0) + mv[0], top: (a.top ?? 0) + mv[1] });
      a.setCoords();
      fc.requestRenderAll();
      record();
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      remove(selIds);
    }
  };

  const layerList = [...objects()].reverse();
  const accepted = design.versions.filter((v) => v.state === "accepted" && v.status !== "quarantined");
  const savedV = savedVersion ? design.versions.find((v) => v.id === savedVersion) : null;
  const sizeInfo = selected && doc ? `${Math.round(selected.getScaledWidth())} × ${Math.round(selected.getScaledHeight())} px, ${Math.round(selected.angle ?? 0)}°` : null;

  // Where the selected layer is on screen (canvas pixels) and in the document, for tests
  // and for anyone checking an exact position.
  const bounds = (() => {
    if (!selected) return undefined;
    const c = selected.getCenterPoint();
    const z = zoomRef.current;
    return JSON.stringify({ cx: c.x * z, cy: c.y * z, w: selected.getScaledWidth() * z, h: selected.getScaledHeight() * z, angle: selected.angle ?? 0, docX: Math.round(c.x), docY: Math.round(c.y), scaleX: selected.scaleX, scaleY: selected.scaleY });
  })();

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_330px]" onKeyDown={onKey} tabIndex={-1} data-testid="layer-editor">
      <Card
        title="Edit layers"
        right={
          <div className="flex flex-wrap items-center gap-1">
            {dirty && <Badge tone="warn">unsaved</Badge>}
            <Button small tone="ghost" disabled={history.current.length < 2} onClick={() => void undo()}>
              Undo
            </Button>
            <Button small tone="ghost" disabled={future.current.length === 0} onClick={() => void redo()}>
              Redo
            </Button>
          </div>
        }
      >
        <div className="mb-2 flex flex-wrap items-center gap-1">
          <Button small tone={tool === "select" ? "gold" : "plain"} onClick={() => (tool === "lasso" ? endLasso() : undefined)} title="Click a layer to move, resize, rotate or stretch it">
            Select / move
          </Button>
          <Button small tone={tool === "lasso" ? "gold" : "plain"} disabled={!ready} onClick={startLasso} title="Draw around part of an image to lift it onto its own layer">
            Lasso → Cut to new layer
          </Button>
          <span className="mx-1 h-5 w-px bg-line" />
          <Button small disabled={!ready} onClick={addText}>
            Add text
          </Button>
          <Button small disabled={!ready} onClick={() => fileSvg.current?.click()}>
            Add SVG
          </Button>
          <Button small disabled={!ready} onClick={() => fileImg.current?.click()}>
            Add image
          </Button>
          <input ref={fileSvg} type="file" accept=".svg,image/svg+xml" hidden data-testid="add-svg" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void act.run(() => onSvgFile(f)); }} />
          <input ref={fileImg} type="file" accept="image/png,image/jpeg,image/webp" hidden data-testid="add-image" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void act.run(() => onImageFile(f)); }} />
        </div>
        {hint && <p className="mb-2 text-xs text-gold">{hint}</p>}
        <div ref={wrapRef} className="w-full">
          <div className="art-surface inline-block rounded-md" style={{ lineHeight: 0 }} data-testid="layer-canvas">
            <canvas ref={elRef} />
          </div>
        </div>
        {loadError && <ErrorBox error={`The editor could not open: ${loadError}`} />}
        <p className="mt-2 text-xs text-mute">
          Click a layer to drag it; corner handles resize with proportions kept, the top handle rotates. Turn on Unlock proportions to get side handles that stretch width or height alone. Double-click text to retype it. Arrow keys nudge (Shift for 10 px); Delete removes; Ctrl+Z undoes.
          {doc && ` Document ${doc.w} × ${doc.h} px, transparent.`}
        </p>
      </Card>

      <div className="space-y-3">
        {cut && preview && (
          <Card title="Cut to new layer: preview">
            <div className="grid grid-cols-2 gap-2 text-[11px] text-mute">
              <div>
                <img src={preview.cut} alt="the cut-out" className="art-surface max-h-36 w-full rounded object-contain" data-testid="cut-preview" />
                New layer
              </div>
              <div>
                <img src={preview.rest} alt="what is left" className="art-surface max-h-36 w-full rounded object-contain" />
                What is left
              </div>
            </div>
            <fieldset className="mt-2 space-y-1 text-xs">
              <legend className="mb-1 text-mute">Fill the gap it leaves</legend>
              {(Object.keys(GAP_LABEL) as GapFill[]).map((g) => (
                <label key={g} className="flex items-center gap-2">
                  <input type="radio" name="gap" checked={gap === g} onChange={() => setGap(g)} /> {GAP_LABEL[g]}
                  {g === "color" && gap === "color" && <input type="color" value={gapColor} onChange={(e) => setGapColor(e.target.value)} aria-label="Gap colour" className="h-5 w-8 rounded border border-line bg-ink" />}
                </label>
              ))}
            </fieldset>
            <p className="mt-1 text-[11px] text-mute">For a drawn repair, save first and use Change an area with AI on the gap.</p>
            <div className="mt-2 flex gap-2">
              <Button small tone="gold" onClick={() => void act.run(applyCut)}>
                Cut to new layer
              </Button>
              <Button small tone="ghost" onClick={() => setCut(null)}>
                Cancel
              </Button>
            </div>
          </Card>
        )}

        <Card title="Layers" right={<span className="text-[11px] text-mute">top first</span>}>
          <ul className="space-y-1 text-xs" data-testid="layers-list">
            {layerList.map((o) => {
              const id = o.layerId!;
              const on = selIds.includes(id);
              return (
                <li key={id} className={cx("flex items-center gap-1 rounded-md border p-1.5", on ? "border-gold bg-coal" : "border-line", !o.visible && "opacity-50")} data-layer-name={o.layerName}>
                  <button className="px-0.5" title={o.visible ? "Hide" : "Show"} aria-label={`${o.visible ? "Hide" : "Show"} ${o.layerName}`} onClick={() => toggle(id, "visible")}>
                    {o.visible ? "👁" : "◌"}
                  </button>
                  <button className="px-0.5" title={o.layerLocked ? "Unlock" : "Lock"} aria-label={`${o.layerLocked ? "Unlock" : "Lock"} ${o.layerName}`} onClick={() => toggle(id, "layerLocked")}>
                    {o.layerLocked ? "🔒" : "🔓"}
                  </button>
                  {renaming === id ? (
                    <input autoFocus className={cx(input, "min-w-0 flex-1 py-0.5 text-xs")} defaultValue={o.layerName} aria-label="Layer name" onBlur={(e) => { rename(id, e.target.value.trim()); setRenaming(null); }} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
                  ) : (
                    <button className="min-w-0 flex-1 truncate text-left" onClick={() => select(id)} onDoubleClick={() => setRenaming(id)} title="Click to select, double-click to rename">
                      {o.layerName ?? "Layer"} <span className="text-mute">· {kindOf(o)}</span>
                    </button>
                  )}
                  <button className="px-1 text-mute hover:text-gold" title="Bring forward" aria-label={`Bring ${o.layerName} forward`} onClick={() => move(id, 1)}>
                    ↑
                  </button>
                  <button className="px-1 text-mute hover:text-gold" title="Send back" aria-label={`Send ${o.layerName} back`} onClick={() => move(id, -1)}>
                    ↓
                  </button>
                  <button className="px-1 text-mute hover:text-bad" title="Remove" aria-label={`Remove ${o.layerName}`} onClick={() => remove([id])}>
                    ✕
                  </button>
                </li>
              );
            })}
          </ul>
          <div className="mt-2 flex flex-wrap gap-1">
            <Button small disabled={selIds.length < 2} onClick={group} title="Shift-click layers on the canvas to select several">
              Group
            </Button>
            <Button small disabled={!selected || kindOf(selected) !== "group" && kindOf(selected) !== "svg"} onClick={ungroup}>
              Ungroup
            </Button>
          </div>
          {accepted.length > 0 && (
            <label className="mt-2 flex items-center gap-2 text-xs text-mute">
              Add art
              <select className={input} value="" onChange={(e) => { const v = design.versions.find((x) => x.id === e.target.value); if (v) void act.run(() => addVersion(v)); }}>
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

        {selected && (
          <Card title="Selected layer">
            <p className="mb-2 text-xs text-mute" data-testid="selected-layer" data-bounds={bounds}>
              {selected.layerName} · {sizeInfo}
            </p>
            <label className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={selected.lockRatio === false} onChange={(e) => setRatio(e.target.checked)} data-testid="unlock-proportions" /> Unlock proportions (stretch width and height on their own)
            </label>
            {isText(selected) && (
              <div className="mt-3 space-y-2">
                <label className="block text-xs text-mute">
                  Wording
                  <input className={cx(input, "mt-1 w-full")} value={selected.text} aria-label="Wording" onChange={(e) => patchText({ text: e.target.value })} />
                </label>
                <div className="grid grid-cols-[1fr_auto_auto] gap-2">
                  <label className="text-xs text-mute">
                    Font
                    <select className={cx(input, "mt-1 w-full")} value={String(selected.fontFamily)} onChange={(e) => patchText({ fontFamily: e.target.value })} aria-label="Font">
                      {FONTS.map((f) => (
                        <option key={f} value={f} style={{ fontFamily: f }}>
                          {f}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="text-xs text-mute">
                    Colour
                    <input type="color" className="mt-1 block h-8 w-10 rounded border border-line bg-ink" value={String(selected.fill ?? "#ffffff")} onChange={(e) => patchText({ fill: e.target.value })} aria-label="Text colour" />
                  </label>
                  <label className="text-xs text-mute">
                    Outline
                    <input type="color" className="mt-1 block h-8 w-10 rounded border border-line bg-ink" value={String(selected.stroke ?? "#141414")} onChange={(e) => patchText({ stroke: e.target.value, strokeWidth: Math.max(1, Number(selected.strokeWidth) || Math.round(Number(selected.fontSize) / 14)) })} aria-label="Outline colour" />
                  </label>
                </div>
                <div className="flex flex-wrap gap-1">
                  <Button small tone={selected.fontWeight === "bold" ? "gold" : "plain"} onClick={() => patchText({ fontWeight: selected.fontWeight === "bold" ? "normal" : "bold" })}>
                    Bold
                  </Button>
                  <Button small tone={selected.fontStyle === "italic" ? "gold" : "plain"} onClick={() => patchText({ fontStyle: selected.fontStyle === "italic" ? "normal" : "italic" })}>
                    Italic
                  </Button>
                  <Button small tone={Number(selected.strokeWidth) > 0 ? "gold" : "plain"} onClick={() => patchText({ strokeWidth: Number(selected.strokeWidth) > 0 ? 0 : Math.max(1, Math.round(Number(selected.fontSize) / 14)) })}>
                    Outline
                  </Button>
                </div>
                <label className="block text-xs text-mute">
                  Letter spacing
                  <input type="range" min={-100} max={800} step={10} value={Number(selected.charSpacing) || 0} onChange={(e) => patchText({ charSpacing: Number(e.target.value) })} className="w-full" aria-label="Letter spacing" />
                </label>
              </div>
            )}
          </Card>
        )}

        <Card title="Save">
          <label className="block text-xs text-mute">
            Name
            <input className={cx(input, "mt-1 w-full")} value={name} onChange={(e) => setName(e.target.value)} aria-label="Layered artwork name" />
          </label>
          <ErrorBox error={act.error} />
          <div className="mt-3 flex flex-wrap gap-2">
            <Button tone="gold" disabled={!operator || !ready || act.busy || !name.trim() || tool === "lasso"} onClick={() => void save(false)}>
              {act.busy ? "Saving…" : docId ? "Save changes" : "Save layered artwork"}
            </Button>
            {docId && (
              <Button tone="ghost" disabled={!operator || act.busy} onClick={() => void save(true)}>
                Save as new
              </Button>
            )}
          </div>
          <p className="mt-2 text-[11px] text-mute">Keeps every layer so you can reopen and change it, and adds the flattened, transparent result as a new version. Earlier versions and the original stay as they are.</p>
          {savedV && !dirty && (
            <div className="mt-3 rounded-md border border-gold/60 p-2 text-xs" data-testid="layered-saved">
              <p className="mb-2">Saved as v{savedV.number}. Put it on a product:</p>
              <div className="flex flex-wrap gap-1">
                <Link className="rounded-md border border-gold px-2 py-1 font-semibold text-gold hover:bg-coal" href={`/showcase?new=1&artwork=${savedV.artwork_id}&side=front`}>
                  Front of the shirt
                </Link>
                <Link className="rounded-md border border-gold px-2 py-1 font-semibold text-gold hover:bg-coal" href={`/showcase?new=1&artwork=${savedV.artwork_id}&side=back`}>
                  Back of the shirt
                </Link>
                <Button small onClick={onPlace}>
                  Other products
                </Button>
              </div>
            </div>
          )}
        </Card>

        {savedDocs.length > 0 && (
          <Card title="Saved layered artwork">
            <ul className="space-y-1 text-xs">
              {savedDocs.map((d) => (
                <li key={d.id} className={cx("flex items-center gap-2 rounded-md border p-1.5", d.id === docId ? "border-gold bg-coal" : "border-line")}>
                  <img src={assetUrl(d.thumbnail)} alt="" className="art-surface h-8 w-8 rounded object-contain" />
                  <span className="min-w-0 flex-1 truncate">
                    {d.name} <span className="text-mute">· v{d.version_number} · {d.layer_count} layers</span>
                  </span>
                  {d.id !== docId && (
                    <Button small tone="ghost" onClick={() => onOpen(d.id)}>
                      Reopen
                    </Button>
                  )}
                </li>
              ))}
            </ul>
            {current && (
              <button className="mt-2 text-[11px] text-mute underline hover:text-gold" onClick={() => onOpen(null)}>
                Start a new layered edit from v{version.number}
              </button>
            )}
          </Card>
        )}
      </div>
    </div>
  );
}
