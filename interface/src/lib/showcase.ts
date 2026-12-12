/** Front + Back product showcase (ADR 0027): types, placement presets and the renderer.
 *
 *  The shirt comes from maps drawn by scripts/showcase/make_garments.py (light and shadow,
 *  how the print shifts along the folds, the outline, where the mineral wash fades). The
 *  browser tints them to the chosen colour and lays the artwork on top: the artwork's
 *  pixels are only moved along the folds and lit like the fabric, never redrawn, so its
 *  lettering, colours and proportions stay as they were saved. */

import { assetUrl } from "@/lib/api";
import { inkedColor, inkedImage, type ArtColor } from "@/lib/artColor";

export type Side = "front" | "back";
export type ShirtColor = "washed_black" | "charcoal" | "gray";
export type PrintLook = "clean" | "soft_wash";

export interface ShowLayer {
  id: string;
  kind: "art" | "text";
  artwork_id?: string | null;
  x: number; // centre, inches from the print area's top-left
  y: number;
  w: number;
  h: number;
  rotation: number;
  lock_aspect: boolean;
  text: string;
  font: string;
  color: string;
  bold: boolean;
  italic: boolean;
}

export interface ArtPick {
  artwork_id: string;
  title: string;
  image: string;
  thumbnail: string;
  width: number | null;
  height: number | null;
  ip_basis?: string;
  commercial_status?: string;
  design_title?: string | null;
  version_number?: number | null;
  is_lead?: boolean;
}

export interface SideState {
  placement: string;
  layers: ShowLayer[];
  /** Artwork Color for everything on this side (ADR 0029). */
  ink?: ArtColor;
  /** Black/White Ink: put the ink on the other tone (see artColor.ts). */
  ink_swap?: boolean;
}

export interface Showcase {
  id: string;
  name: string;
  garment: string;
  color: ShirtColor;
  print_look: PrintLook;
  front: SideState & { print_area: { width_in: number; height_in: number } };
  back: SideState & { print_area: { width_in: number; height_in: number } };
  warnings: string[];
  front_asset_id: string | null;
  back_asset_id: string | null;
  showcase_asset_id: string | null;
  artworks: Record<string, { title: string; image: string; width: number | null; height: number | null; status: string }>;
  updated_at: string;
  updated_by: string;
  /** The project the try-on was made for (ADR 0031). */
  project_id?: string | null;
}

export interface ShowcaseSummary {
  id: string;
  name: string;
  color: ShirtColor;
  showcase_asset_id: string | null;
  updated_at: string;
  updated_by: string;
}

export const COLORS: { key: ShirtColor; name: string; hex: string }[] = [
  { key: "washed_black", name: "Washed black", hex: "#2a2a2a" },
  { key: "charcoal", name: "Charcoal", hex: "#45474a" },
  { key: "gray", name: "Gray", hex: "#8b8b89" },
];

export const FONTS = ["Impact", "Arial Black", "Arial", "Georgia", "Times New Roman", "Courier New", "Trebuchet MS", "Verdana"];
export const DPI = 300;

/** The garment maps' geometry (interface/public/garments/garments.json). */
export const GARMENT = {
  width: 1600,
  height: 1320,
  ppi: 40,
  areas: {
    front: { x_in: 14.0, y_in: 6.2, width_in: 12.0, height_in: 14.0 },
    back: { x_in: 14.0, y_in: 4.6, width_in: 12.0, height_in: 16.0 },
  } as Record<Side, { x_in: number; y_in: number; width_in: number; height_in: number }>,
};

/** Where art goes when it is chosen: it is fitted inside the box (inches, print area). */
export const PLACEMENTS: Record<Side, { key: string; name: string; hint: string; box: { x: number; top: number; w: number; h: number } }[]> = {
  front: [
    { key: "center_chest", name: "Center chest", hint: "Small emblem or symbol in the middle of the chest", box: { x: 6, top: 0.9, w: 4, h: 7 } },
    { key: "left_chest", name: "Left chest", hint: "Small logo over the heart", box: { x: 9.1, top: 0.8, w: 3.4, h: 3.4 } },
    { key: "full_front", name: "Full front", hint: "Large graphic across the front", box: { x: 6, top: 0.5, w: 11, h: 13 } },
  ],
  back: [
    { key: "full_back", name: "Full back", hint: "Large illustration filling the back", box: { x: 6, top: 0.4, w: 11.5, h: 15.4 } },
    { key: "upper_back", name: "Upper back", hint: "Wide graphic across the shoulders", box: { x: 6, top: 0.5, w: 11, h: 8 } },
    { key: "below_collar", name: "Below the collar", hint: "Small mark just under the neck", box: { x: 6, top: 0.2, w: 3, h: 2.2 } },
  ],
};

export const uid = () => Math.random().toString(36).slice(2, 10);

export function fontCss(l: ShowLayer, px: number): string {
  return `${l.italic ? "italic " : ""}${l.bold ? "bold " : ""}${px}px "${l.font}"`;
}

export function textWidth(l: ShowLayer): number {
  if (typeof document === "undefined") return l.w;
  const c = document.createElement("canvas").getContext("2d");
  if (!c) return l.w;
  c.font = fontCss(l, 100);
  return Math.max(0.1, (c.measureText(l.text || " ").width / 100) * l.h);
}

export function corners(l: ShowLayer): { x: number; y: number }[] {
  const r = (l.rotation * Math.PI) / 180;
  const cos = Math.cos(r);
  const sin = Math.sin(r);
  return (
    [
      [-l.w / 2, -l.h / 2],
      [l.w / 2, -l.h / 2],
      [l.w / 2, l.h / 2],
      [-l.w / 2, l.h / 2],
    ] as [number, number][]
  ).map(([x, y]) => ({ x: l.x + x * cos - y * sin, y: l.y + x * sin + y * cos }));
}

export function outside(l: ShowLayer, side: Side): boolean {
  const a = GARMENT.areas[side];
  return corners(l).some((c) => c.x < -0.01 || c.y < -0.01 || c.x > a.width_in + 0.01 || c.y > a.height_in + 0.01);
}

/** An art layer for a picked artwork, fitted into a placement's box. */
export function artLayer(pick: { artwork_id: string; width: number | null; height: number | null }, side: Side, placement: string): ShowLayer {
  const p = PLACEMENTS[side].find((q) => q.key === placement) ?? PLACEMENTS[side][0]!;
  const aspect = pick.width && pick.height ? pick.width / pick.height : 1;
  let w = p.box.w;
  let h = w / aspect;
  if (h > p.box.h) {
    h = p.box.h;
    w = h * aspect;
  }
  return { id: uid(), kind: "art", artwork_id: pick.artwork_id, x: p.box.x, y: p.box.top + h / 2, w, h, rotation: 0, lock_aspect: true, text: "", font: "Arial Black", color: "#ffffff", bold: false, italic: false };
}

/** Move an existing art layer into a placement's box (keeping its proportions). */
export function placeInto(l: ShowLayer, side: Side, placement: string): ShowLayer {
  const p = PLACEMENTS[side].find((q) => q.key === placement) ?? PLACEMENTS[side][0]!;
  const aspect = l.w / l.h;
  let w = p.box.w;
  let h = w / aspect;
  if (h > p.box.h) {
    h = p.box.h;
    w = h * aspect;
  }
  return { ...l, x: p.box.x, y: p.box.top + h / 2, w, h, rotation: 0 };
}

export function headline(text: string, side: Side): ShowLayer {
  const l: ShowLayer = { id: uid(), kind: "text", x: GARMENT.areas[side].width_in / 2, y: 1.0, w: 1, h: 1.5, rotation: 0, lock_aspect: true, text, font: "Impact", color: "#e8dcbe", bold: false, italic: false };
  l.w = textWidth(l);
  // A long line is set smaller so it stays inside the print area.
  const max = GARMENT.areas[side].width_in - 0.6;
  if (l.w > max) {
    l.h = (l.h * max) / l.w;
    l.w = max;
  }
  l.y = 0.3 + l.h / 2;
  return l;
}

/** A large headline across the top of the print area, set to sit behind the artwork
 *  (ADR 0033: type behind art). */
export function bigHeadline(text: string, side: Side): ShowLayer {
  const l = headline(text, side);
  const max = GARMENT.areas[side].width_in - 0.6;
  const big = { ...l, h: 3.2 };
  big.w = textWidth(big);
  if (big.w > max) {
    big.h = (big.h * max) / big.w;
    big.w = max;
  }
  return { ...big, y: 0.3 + big.h / 2 };
}

/** Fit an art layer so it overlaps the lower part of a headline set behind it: the figure
 *  covers about a third of the letter height, so the words still read. */
export function artOver(art: ShowLayer, text: ShowLayer, side: Side): ShowLayer {
  const a = GARMENT.areas[side];
  const top = text.y + text.h * 0.15;
  const room = a.height_in - 0.2 - top;
  const aspect = art.w / art.h;
  let h = Math.min(art.h, room);
  let w = h * aspect;
  if (w > a.width_in - 0.4) {
    w = a.width_in - 0.4;
    h = w / aspect;
  }
  return { ...art, w, h, x: a.width_in / 2, y: top + h / 2 };
}

/** Fit an art layer below a headline: inside the placement's width, starting under the
 *  lettering, so the words stay readable and nothing leaves the print area. */
export function artBelow(art: ShowLayer, text: ShowLayer, side: Side): ShowLayer {
  const a = GARMENT.areas[side];
  const top = text.y + text.h / 2 + 0.3;
  const room = a.height_in - 0.2 - top;
  if (art.y - art.h / 2 >= top) return art;
  const aspect = art.w / art.h;
  let h = Math.min(art.h, room);
  let w = h * aspect;
  if (w > art.w) {
    w = art.w;
    h = w / aspect;
  }
  return { ...art, w, h, y: top + h / 2 };
}

// ---- images ---------------------------------------------------------------------------

const imageCache = new Map<string, Promise<HTMLImageElement>>();

export function loadImage(src: string): Promise<HTMLImageElement> {
  let p = imageCache.get(src);
  if (!p) {
    p = new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => {
        imageCache.delete(src);
        reject(new Error(`could not load ${src}`));
      };
      img.src = src;
    });
    imageCache.set(src, p);
  }
  return p;
}

export async function artImages(layers: ShowLayer[], images: Record<string, string>): Promise<Map<string, HTMLImageElement>> {
  const out = new Map<string, HTMLImageElement>();
  for (const l of layers) {
    if (l.kind !== "art" || !l.artwork_id || out.has(l.artwork_id)) continue;
    const id = images[l.artwork_id];
    if (id) out.set(l.artwork_id, await loadImage(assetUrl(id)));
  }
  return out;
}

/** Draw the layers at `scale` pixels per inch, origin at the print area's corner, in the
 *  side's Artwork Color. */
export function drawLayers(c: CanvasRenderingContext2D, layers: ShowLayer[], imgs: Map<string, HTMLImageElement>, scale: number, ink: ArtColor = "original", swap = false) {
  c.imageSmoothingQuality = "high";
  for (const l of layers) {
    c.save();
    c.translate(l.x * scale, l.y * scale);
    c.rotate((l.rotation * Math.PI) / 180);
    if (l.kind === "art") {
      const img = l.artwork_id ? imgs.get(l.artwork_id) : undefined;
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

/** The transparent print file for one side, at 300 dpi. */
export function printFile(side: Side, layers: ShowLayer[], imgs: Map<string, HTMLImageElement>, ink: ArtColor = "original", swap = false, dpi = DPI): HTMLCanvasElement {
  const a = GARMENT.areas[side];
  const cv = document.createElement("canvas");
  cv.width = Math.round(a.width_in * dpi);
  cv.height = Math.round(a.height_in * dpi);
  drawLayers(cv.getContext("2d")!, layers, imgs, dpi, ink, swap);
  return cv;
}

// ---- the shirt --------------------------------------------------------------------------

interface Maps {
  k: number;
  w: number;
  h: number;
  map: Record<Side, Uint8ClampedArray>;
  wear: Record<Side, Uint8ClampedArray>;
  wash: Uint8ClampedArray; // 1024 x 1024, R channel
  backdrop: HTMLImageElement;
}

const mapCache = new Map<number, Promise<Maps>>();

function pixels(img: HTMLImageElement, w: number, h: number): Uint8ClampedArray {
  const cv = document.createElement("canvas");
  cv.width = w;
  cv.height = h;
  const c = cv.getContext("2d", { willReadFrequently: true })!;
  c.imageSmoothingEnabled = true;
  c.imageSmoothingQuality = "high";
  c.drawImage(img, 0, 0, w, h);
  return c.getImageData(0, 0, w, h).data;
}

/** The garment maps at `k` times their drawn size (1 = 40 px per inch). */
export function garmentMaps(k: number): Promise<Maps> {
  let p = mapCache.get(k);
  if (!p) {
    p = (async () => {
      const [front, back, wearF, wearB, wash, backdrop] = await Promise.all(
        ["tee_front.png", "tee_back.png", "tee_front_wear.png", "tee_back_wear.png", "wash.png", "backdrop.jpg"].map((f) => loadImage(`/garments/${f}`)),
      );
      const w = Math.round(GARMENT.width * k);
      const h = Math.round(GARMENT.height * k);
      return {
        k,
        w,
        h,
        map: { front: pixels(front!, w, h), back: pixels(back!, w, h) },
        wear: { front: pixels(wearF!, w, h), back: pixels(wearB!, w, h) },
        wash: pixels(wash!, 1024, 1024),
        backdrop: backdrop!,
      };
    })();
    p.catch(() => mapCache.delete(k));
    mapCache.set(k, p);
  }
  return p;
}

function hexRgb(hex: string): [number, number, number] {
  const n = Number.parseInt(hex.slice(1), 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}

/** One side of the shirt, lit and washed, with that side's print following the folds.
 *  `print` is the side's print area drawn at the maps' pixels per inch (or null). */
export function renderGarment(maps: Maps, side: Side, color: ShirtColor, look: PrintLook, print: HTMLCanvasElement | null): HTMLCanvasElement {
  const { w, h, k } = maps;
  const cv = document.createElement("canvas");
  cv.width = w;
  cv.height = h;
  const c = cv.getContext("2d")!;
  const out = c.createImageData(w, h);
  const o = out.data;
  const m = maps.map[side];
  const wear = maps.wear[side];
  const wash = maps.wash;
  const base = hexRgb(COLORS.find((x) => x.key === color)!.hex);
  const lum = (base[0] + base[1] + base[2]) / 3;
  const amt = 0.1 + 0.25 * (1 - lum);
  const area = GARMENT.areas[side];
  const ppi = GARMENT.ppi * k;
  const ax = area.x_in * ppi;
  const ay = area.y_in * ppi;
  let pd: Uint8ClampedArray | null = null;
  let pw = 0;
  let ph = 0;
  if (print) {
    pw = print.width;
    ph = print.height;
    pd = print.getContext("2d", { willReadFrequently: true })!.getImageData(0, 0, pw, ph).data;
  }
  const soft = look === "soft_wash";
  for (let y = 0; y < h; y++) {
    const wy = (Math.floor(y / k) & 1023) * 1024;
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      const alpha = m[i + 3]!;
      if (alpha === 0) continue;
      const shade = m[i]! / 128;
      const ww = wash[(wy + (Math.floor(x / k) & 1023)) * 4]! / 255 - 0.5;
      const wr = wear[i]! / 255;
      const lift = Math.max(-1, Math.min(1, ww * 2)) * amt + wr * 0.18 * (1 - lum * 0.6);
      const hi = Math.max(shade - 1, 0) * 0.1;
      let r = (base[0] * (1 + lift * 0.6) + lift * 0.35 * (1 - lum)) * shade + hi;
      let g = (base[1] * (1 + lift * 0.6) + lift * 0.35 * (1 - lum)) * shade + hi;
      let b = (base[2] * (1 + lift * 0.6) + lift * 0.35 * (1 - lum)) * shade + hi;
      if (pd) {
        // where this bit of fabric's print comes from, after following the folds
        const sx = x + (m[i + 1]! - 128) * k - ax;
        const sy = y + (m[i + 2]! - 128) * k - ay;
        if (sx > -1 && sy > -1 && sx < pw && sy < ph) {
          const x0 = Math.floor(sx);
          const y0 = Math.floor(sy);
          const fx = sx - x0;
          const fy = sy - y0;
          let pr = 0;
          let pg = 0;
          let pb = 0;
          let pa = 0;
          for (let q = 0; q < 4; q++) {
            const xx = x0 + (q & 1);
            const yy = y0 + (q >> 1);
            if (xx < 0 || yy < 0 || xx >= pw || yy >= ph) continue;
            const wgt = (q & 1 ? fx : 1 - fx) * (q >> 1 ? fy : 1 - fy);
            const j = (yy * pw + xx) * 4;
            const a = (pd[j + 3]! / 255) * wgt;
            pr += pd[j]! * a;
            pg += pd[j + 1]! * a;
            pb += pd[j + 2]! * a;
            pa += a;
          }
          if (pa > 0.002) {
            const light = Math.min(shade, 1.2) * (1 + 0.18 * ww);
            const ink = soft ? Math.max(0, Math.min(1, 1 + ww * 0.5 - wr * 0.3)) * 0.96 : 0.985;
            const al = pa * ink;
            r = r * (1 - al) + ((pr / pa / 255) * light) * al;
            g = g * (1 - al) + ((pg / pa / 255) * light) * al;
            b = b * (1 - al) + ((pb / pa / 255) * light) * al;
          }
        }
      }
      o[i] = r * 255;
      o[i + 1] = g * 255;
      o[i + 2] = b * 255;
      o[i + 3] = alpha;
    }
  }
  c.putImageData(out, 0, 0);
  return cv;
}

/** A side's layers drawn on its print area at the maps' resolution, for renderGarment. */
export function printForGarment(maps: Maps, side: Side, layers: ShowLayer[], imgs: Map<string, HTMLImageElement>, ink: ArtColor = "original", swap = false): HTMLCanvasElement | null {
  if (!layers.length) return null;
  const a = GARMENT.areas[side];
  const ppi = GARMENT.ppi * maps.k;
  const cv = document.createElement("canvas");
  cv.width = Math.round(a.width_in * ppi);
  cv.height = Math.round(a.height_in * ppi);
  const c = cv.getContext("2d")!;
  // only what prints: the print area clips like the print file
  drawLayers(c, layers, imgs, ppi, ink, swap);
  return cv;
}

/** The combined picture: front toward the upper left, back overlapping toward the lower
 *  right, on the textured backdrop with soft studio shadows. */
export function composeShowcase(maps: Maps, front: HTMLCanvasElement, back: HTMLCanvasElement, size: number): HTMLCanvasElement {
  const cv = document.createElement("canvas");
  cv.width = size;
  cv.height = size;
  const c = cv.getContext("2d")!;
  c.imageSmoothingQuality = "high";
  c.drawImage(maps.backdrop, 0, 0, size, size);
  const u = size / 2400;
  const gw = GARMENT.width * 1.05 * u;
  const gh = GARMENT.height * 1.05 * u;
  const put = (g: HTMLCanvasElement, x: number, y: number) => {
    c.save();
    c.filter = `blur(${Math.round(26 * u)}px) brightness(0)`;
    c.globalAlpha = 0.42;
    c.drawImage(g, x + 30 * u, y + 42 * u, gw, gh);
    c.restore();
    c.save();
    c.filter = `blur(${Math.round(6 * u)}px) brightness(0)`;
    c.globalAlpha = 0.35;
    c.drawImage(g, x + 6 * u, y + 9 * u, gw, gh);
    c.restore();
    c.drawImage(g, x, y, gw, gh);
  };
  put(front, 40 * u, 180 * u);
  put(back, 700 * u, 880 * u);
  return cv;
}

/** A blank side (no print) as a data URL, for the placement editor. */
export async function blankSide(side: Side, color: ShirtColor): Promise<string> {
  const maps = await garmentMaps(0.5);
  return renderGarment(maps, side, color, "clean", null).toDataURL("image/png");
}

/** The full realistic showcase from both sides' layers. */
export async function renderShowcase(
  st: { color: ShirtColor; look: PrintLook; front: ShowLayer[]; back: ShowLayer[]; frontInk?: ArtColor; backInk?: ArtColor; frontSwap?: boolean; backSwap?: boolean },
  images: Record<string, string>,
  quality: "preview" | "final",
): Promise<HTMLCanvasElement> {
  const maps = await garmentMaps(quality === "final" ? 2 : 1);
  await document.fonts?.ready;
  const imgs = await artImages([...st.front, ...st.back], images);
  const f = renderGarment(maps, "front", st.color, st.look, printForGarment(maps, "front", st.front, imgs, st.frontInk, st.frontSwap));
  const b = renderGarment(maps, "back", st.color, st.look, printForGarment(maps, "back", st.back, imgs, st.backInk, st.backSwap));
  return composeShowcase(maps, f, b, quality === "final" ? 3000 : 1600);
}

/** A saved colorway: shirt colour, print look and each side's Artwork Color (ADR 0029). */
export interface Colorway {
  id: string;
  name: string;
  color: ShirtColor;
  print_look: PrintLook;
  front_ink: ArtColor;
  back_ink: ArtColor;
  front_ink_swap: boolean;
  back_ink_swap: boolean;
  created_by: string;
  created_at: string;
}

// ---- downloads ---------------------------------------------------------------------------

const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function crc32(bytes: Uint8Array): number {
  let c = 0xffffffff;
  for (const b of bytes) c = CRC_TABLE[(c ^ b) & 0xff]! ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

/** A canvas as PNG bytes that say `dpi` (a pHYs chunk after IHDR), like the stored print
 *  files, so print software reads the physical size. Browsers write no resolution. */
export function pngWithDpi(cv: HTMLCanvasElement, dpi: number): Blob {
  const bin = atob(cv.toDataURL("image/png").split(",", 2)[1]!);
  const png = Uint8Array.from(bin, (ch) => ch.charCodeAt(0));
  const ppm = Math.round(dpi / 0.0254);
  const chunk = new Uint8Array(21);
  const v = new DataView(chunk.buffer);
  v.setUint32(0, 9);
  chunk.set([0x70, 0x48, 0x59, 0x73], 4); // "pHYs"
  v.setUint32(8, ppm);
  v.setUint32(12, ppm);
  chunk[16] = 1; // unit: metre
  v.setUint32(17, crc32(chunk.subarray(4, 17)));
  const ihdrEnd = 8 + 25; // signature + IHDR (4 length + 4 type + 13 data + 4 crc)
  const out = new Uint8Array(png.length + chunk.length);
  out.set(png.subarray(0, ihdrEnd));
  out.set(chunk, ihdrEnd);
  out.set(png.subarray(ihdrEnd), ihdrEnd + chunk.length);
  return new Blob([out], { type: "image/png" });
}
