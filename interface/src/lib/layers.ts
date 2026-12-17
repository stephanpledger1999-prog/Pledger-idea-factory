/** Pixel work for the layer editor (ADR 0028): lasso cut-outs and filling the gap a
 *  cut-out leaves behind. Pure canvas code, no Fabric, so it can be tested on its own. */

import { assetUrl } from "@/lib/api";

export type Pt = { x: number; y: number };
export type GapFill = "transparent" | "color" | "smart";

export const GAP_LABEL: Record<GapFill, string> = {
  smart: "Blend from the surrounding art",
  color: "Fill with one colour",
  transparent: "Leave it transparent",
};

export interface CutResult {
  /** The cut-out, cropped to its bounds (transparent outside the lasso). */
  cut: HTMLCanvasElement;
  /** Where the cut-out sits in the source image, in source pixels. */
  box: { x: number; y: number; w: number; h: number };
  /** The source without the cut-out (gap not yet filled). */
  rest: HTMLCanvasElement;
  /** 1 where the gap is (inside the lasso and the art had something there). */
  hole: Uint8Array;
  /** The average colour around the gap, a starting point for "one colour". */
  around: string;
}

function canvasOf(w: number, h: number): HTMLCanvasElement {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  return c;
}

function ctx2d(c: HTMLCanvasElement): CanvasRenderingContext2D {
  return c.getContext("2d", { willReadFrequently: true })!;
}

function polygon(c: CanvasRenderingContext2D, pts: Pt[], dx = 0, dy = 0) {
  c.beginPath();
  pts.forEach((p, i) => (i ? c.lineTo(p.x - dx, p.y - dy) : c.moveTo(p.x - dx, p.y - dy)));
  c.closePath();
}

const hex = (n: number) => Math.round(Math.max(0, Math.min(255, n))).toString(16).padStart(2, "0");

/** Cut the lasso (points in the source image's own pixels) out of an image. Returns null
 *  when the lasso holds nothing visible. */
export function cutOut(source: CanvasImageSource, w: number, h: number, pts: Pt[]): CutResult | null {
  if (pts.length < 3) return null;
  const xs = pts.map((p) => p.x);
  const ys = pts.map((p) => p.y);
  const x0 = Math.max(0, Math.floor(Math.min(...xs)));
  const y0 = Math.max(0, Math.floor(Math.min(...ys)));
  const x1 = Math.min(w, Math.ceil(Math.max(...xs)));
  const y1 = Math.min(h, Math.ceil(Math.max(...ys)));
  if (x1 - x0 < 1 || y1 - y0 < 1) return null;
  const box = { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };

  const src = canvasOf(w, h);
  ctx2d(src).drawImage(source, 0, 0, w, h);

  // The selection as a mask over the box (anti-aliased edge kept in the cut-out).
  const maskC = canvasOf(box.w, box.h);
  const mc = ctx2d(maskC);
  mc.fillStyle = "#fff";
  polygon(mc, pts, x0, y0);
  mc.fill();
  const mask = mc.getImageData(0, 0, box.w, box.h).data;

  const cut = canvasOf(box.w, box.h);
  const cc = ctx2d(cut);
  cc.drawImage(src, x0, y0, box.w, box.h, 0, 0, box.w, box.h);
  const cd = cc.getImageData(0, 0, box.w, box.h);
  let any = false;
  for (let i = 0; i < mask.length; i += 4) {
    const a = (cd.data[i + 3]! * mask[i + 3]!) / 255;
    cd.data[i + 3] = a;
    if (a > 8) any = true;
  }
  if (!any) return null;
  cc.putImageData(cd, 0, 0);

  const rest = canvasOf(w, h);
  const rc = ctx2d(rest);
  rc.drawImage(src, 0, 0);
  const rd = rc.getImageData(x0, y0, box.w, box.h);
  const orig = ctx2d(src).getImageData(x0, y0, box.w, box.h).data;
  const hole = new Uint8Array(box.w * box.h);
  for (let p = 0, i = 0; p < hole.length; p++, i += 4) {
    const m = mask[i + 3]! / 255;
    if (m > 0) {
      rd.data[i + 3] = rd.data[i + 3]! * (1 - m);
      if (orig[i + 3]! > 0) hole[p] = 1;
    }
  }
  rc.putImageData(rd, x0, y0);

  // The colour just around the gap.
  let r = 0, g = 0, b = 0, n = 0;
  for (let y = 0; y < box.h; y++) {
    for (let x = 0; x < box.w; x++) {
      const p = y * box.w + x;
      if (hole[p]) continue;
      const near = (x > 0 && hole[p - 1]) || (x < box.w - 1 && hole[p + 1]) || (y > 0 && hole[p - box.w]) || (y < box.h - 1 && hole[p + box.w]);
      const i = p * 4;
      if (near && orig[i + 3]! > 128) {
        r += orig[i]!;
        g += orig[i + 1]!;
        b += orig[i + 2]!;
        n++;
      }
    }
  }
  const around = n ? `#${hex(r / n)}${hex(g / n)}${hex(b / n)}` : "#000000";
  return { cut, box, rest, hole, around };
}

/** The image without the cut-out, with its gap filled as chosen. */
export function fillGap(c: CutResult, mode: GapFill, color: string, original: CanvasImageSource): HTMLCanvasElement {
  const out = canvasOf(c.rest.width, c.rest.height);
  const oc = ctx2d(out);
  oc.drawImage(c.rest, 0, 0);
  if (mode === "transparent") return out;
  const { x: x0, y: y0, w, h } = c.box;
  const img = oc.getImageData(x0, y0, w, h);
  const d = img.data;
  const src = canvasOf(c.rest.width, c.rest.height);
  ctx2d(src).drawImage(original, 0, 0, c.rest.width, c.rest.height);
  const orig = ctx2d(src).getImageData(x0, y0, w, h).data;
  if (mode === "color") {
    const rr = parseInt(color.slice(1, 3), 16);
    const gg = parseInt(color.slice(3, 5), 16);
    const bb = parseInt(color.slice(5, 7), 16);
    for (let p = 0, i = 0; p < c.hole.length; p++, i += 4) {
      if (!c.hole[p]) continue;
      d[i] = rr;
      d[i + 1] = gg;
      d[i + 2] = bb;
      d[i + 3] = orig[i + 3]!; // keep the art's own outline
    }
    oc.putImageData(img, x0, y0);
    return out;
  }
  // Smart: fill from the edge inwards, each pixel the average of its already-known
  // neighbours (onion peel, one pass in breadth-first order), then soften a little.
  // Pixels at the box edge that are in the hole read the full image around the box.
  const pad = 1;
  const W = w + 2 * pad;
  const H = h + 2 * pad;
  const big = oc.getImageData(Math.max(0, x0 - pad), Math.max(0, y0 - pad), W, H);
  const offX = x0 - pad < 0 ? x0 - pad : 0; // -1 when the box touches the left edge
  const offY = y0 - pad < 0 ? y0 - pad : 0;
  const at = (x: number, y: number) => (y + pad + offY) * big.width + (x + pad + offX);
  const known = new Uint8Array(big.width * big.height).fill(1);
  const order: number[] = [];
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (c.hole[y * w + x]) known[at(x, y)] = 0;
  // Transparent neighbours (outside the art) don't count as known colour.
  const bd = big.data;
  const usable = (q: number) => known[q] === 1 && bd[q * 4 + 3]! > 0;
  const queue: number[] = [];
  const seen = new Uint8Array(known.length);
  const BW = big.width;
  const BH = big.height;
  const nb = [-1, 1, -BW, BW, -BW - 1, -BW + 1, BW - 1, BW + 1];
  for (let q = 0; q < known.length; q++) {
    if (known[q]) continue;
    const x = q % BW;
    const y = (q / BW) | 0;
    for (const o of nb) {
      const r = q + o;
      const rx = r % BW;
      if (r < 0 || r >= known.length || Math.abs(rx - x) > 1 || Math.abs(((r / BW) | 0) - y) > 1) continue;
      if (usable(r)) {
        queue.push(q);
        seen[q] = 1;
        break;
      }
    }
  }
  for (let head = 0; head < queue.length; head++) {
    const q = queue[head]!;
    const x = q % BW;
    const y = (q / BW) | 0;
    let r = 0, g = 0, b = 0, a = 0, n = 0;
    for (const o of nb) {
      const s = q + o;
      if (s < 0 || s >= known.length) continue;
      const sx = s % BW;
      const sy = (s / BW) | 0;
      if (Math.abs(sx - x) > 1 || Math.abs(sy - y) > 1) continue;
      if (usable(s)) {
        const i = s * 4;
        r += bd[i]!;
        g += bd[i + 1]!;
        b += bd[i + 2]!;
        a += bd[i + 3]!;
        n++;
      } else if (!known[s] && !seen[s]) {
        seen[s] = 1;
        queue.push(s);
      }
    }
    const i = q * 4;
    if (n) {
      bd[i] = r / n;
      bd[i + 1] = g / n;
      bd[i + 2] = b / n;
      bd[i + 3] = a / n;
    }
    known[q] = 1;
    order.push(q);
  }
  // Smooth the fill: relax every filled pixel towards the average of its neighbours
  // (a harmonic fill, edges held fixed). The onion peel alone leaves streaks along the
  // directions it grew in; sweeping forwards and backwards in turn removes them.
  // Bounded work (this runs on the UI thread while previewing): about four million pixel
  // visits in all, so a big lasso gets fewer sweeps instead of freezing the editor.
  const iterations = Math.max(4, Math.min(160, Math.round(Math.sqrt(order.length) * 2), Math.floor(4_000_000 / Math.max(1, order.length))));
  for (let it = 0; it < iterations; it++) {
    const forward = it % 2 === 0;
    for (let k = 0; k < order.length; k++) {
      const q = order[forward ? k : order.length - 1 - k]!;
      const x = q % BW;
      const y = (q / BW) | 0;
      let r = 0, g = 0, b = 0, n = 0;
      for (const o of nb) {
        const s2 = q + o;
        if (s2 < 0 || s2 >= known.length) continue;
        const sx = s2 % BW;
        const sy = (s2 / BW) | 0;
        if (Math.abs(sx - x) > 1 || Math.abs(sy - y) > 1) continue;
        const i2 = s2 * 4;
        if (bd[i2 + 3]! === 0) continue;
        r += bd[i2]!;
        g += bd[i2 + 1]!;
        b += bd[i2 + 2]!;
        n++;
      }
      if (n) {
        const i2 = q * 4;
        bd[i2] = r / n;
        bd[i2 + 1] = g / n;
        bd[i2 + 2] = b / n;
      }
    }
  }
  // Keep the art's own outline: the filled gap is exactly as opaque as the art was there.
  for (const q of order) {
    const x = (q % BW) - pad - offX;
    const y = ((q / BW) | 0) - pad - offY;
    if (x < 0 || y < 0 || x >= w || y >= h) continue;
    const i = q * 4;
    bd[i + 3] = orig[(y * w + x) * 4 + 3]!;
  }
  oc.putImageData(big, Math.max(0, x0 - pad), Math.max(0, y0 - pad));
  return out;
}

const ASSET_URL = /\/api\/assets\/([0-9a-fA-F-]{36})\/file(?:\?.*)?$/;

/** Image sources as the server keeps them: the factory's own images as asset:<id>. */
export function toStored(doc: unknown): unknown {
  if (Array.isArray(doc)) return doc.map(toStored);
  if (doc && typeof doc === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(doc)) {
      if (k === "src" && typeof v === "string") {
        const m = ASSET_URL.exec(v);
        out[k] = m ? `asset:${m[1]}` : v;
      } else out[k] = toStored(v);
    }
    return out;
  }
  return doc;
}

/** And back to addresses the browser can load. */
export function fromStored(doc: unknown): unknown {
  if (Array.isArray(doc)) return doc.map(fromStored);
  if (doc && typeof doc === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(doc)) {
      if (k === "src" && typeof v === "string" && v.startsWith("asset:")) out[k] = assetUrl(v.slice(6));
      else out[k] = fromStored(v);
    }
    return out;
  }
  return doc;
}
