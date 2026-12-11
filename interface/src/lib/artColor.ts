/** Artwork Color: Original, Grayscale, Black Ink or White Ink (ADR 0029).
 *
 *  One function turns an artwork image into what prints, and every place that draws art
 *  (the placement editor, the realistic preview and the 300 dpi print file) goes through
 *  it, so the preview and the exported file always match.
 *
 *  - Original: the artwork's own pixels.
 *  - Grayscale: each pixel's brightness, so shading and detail stay.
 *  - Black Ink / White Ink: a single-colour print. Every pixel becomes the ink colour and
 *    only its coverage (alpha) varies; the transparent background stays transparent.
 *    Art that is already one flat colour (a logo, lettering) is printed as its shape.
 *    Art with shading is separated by brightness: white ink prints where the art is light
 *    (the dark parts let a dark shirt show through), black ink prints where it is dark.
 *    "Swap" turns that round (white ink on the dark parts, black ink on the light parts),
 *    for art drawn for the other shirt colour: light lettering then prints solid in black
 *    ink and its dark outlines become gaps. */

export type ArtColor = "original" | "grayscale" | "black_ink" | "white_ink";

export const ART_COLORS: { key: ArtColor; name: string; hint: string }[] = [
  { key: "original", name: "Original", hint: "The artwork's own colours." },
  { key: "grayscale", name: "Grayscale", hint: "Shades of gray; keeps the shading." },
  { key: "black_ink", name: "Black Ink", hint: "One-colour print in black; background stays transparent." },
  { key: "white_ink", name: "White Ink", hint: "One-colour print in white; background stays transparent." },
];

export const INK_HEX: Record<"black_ink" | "white_ink", string> = { black_ink: "#000000", white_ink: "#ffffff" };

/** Which parts of shaded art take the ink, in words. */
export function inkTarget(mode: ArtColor, swap: boolean): string {
  if (mode !== "black_ink" && mode !== "white_ink") return "";
  return (mode === "white_ink") !== swap ? "light parts" : "dark parts";
}

export const artColorName = (k: ArtColor | undefined | null) => ART_COLORS.find((c) => c.key === (k ?? "original"))?.name ?? "Original";

/** Below this spread of brightness the art counts as one flat colour (printed as its shape). */
const FLAT_SPREAD = 0.1;
/** Brightness below LO (white ink) / above HI (black ink) prints nothing; in between it ramps. */
const LO = 0.1;
const HI = 0.9;

const luma = (r: number, g: number, b: number) => (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;

/** Recolour RGBA pixels in place. Exported for the tests. */
export function inkPixels(d: Uint8ClampedArray, mode: ArtColor, swap = false): void {
  if (mode === "original") return;
  if (mode === "grayscale") {
    for (let i = 0; i < d.length; i += 4) {
      const y = Math.round(luma(d[i]!, d[i + 1]!, d[i + 2]!) * 255);
      d[i] = d[i + 1] = d[i + 2] = y;
    }
    return;
  }
  // how varied is the art's brightness? (alpha-weighted, visible pixels only)
  let n = 0;
  let s = 0;
  let s2 = 0;
  for (let i = 0; i < d.length; i += 4) {
    const a = d[i + 3]! / 255;
    if (a < 0.1) continue;
    const y = luma(d[i]!, d[i + 1]!, d[i + 2]!);
    n += a;
    s += a * y;
    s2 += a * y * y;
  }
  const mean = n ? s / n : 0;
  const flat = !n || Math.sqrt(Math.max(0, s2 / n - mean * mean)) < FLAT_SPREAD;
  const v = mode === "white_ink" ? 255 : 0;
  for (let i = 0; i < d.length; i += 4) {
    let cover = 1;
    if (!flat) {
      const y = luma(d[i]!, d[i + 1]!, d[i + 2]!);
      const t = Math.min(1, Math.max(0, (y - LO) / (HI - LO)));
      cover = (mode === "white_ink") !== swap ? t : 1 - t;
    }
    const a = Math.round(d[i + 3]! * cover);
    d[i] = d[i + 1] = d[i + 2] = v;
    d[i + 3] = a < 4 ? 0 : a;
  }
}

const cache = new WeakMap<CanvasImageSource, Map<string, HTMLCanvasElement>>();

/** Cache key: the swap only matters for the two inks. */
const keyOf = (m: ArtColor, swap: boolean) => (m === "black_ink" || m === "white_ink") && swap ? `${m}:swap` : m;

/** The artwork image as it prints in `mode` (cached per image). Original returns the image. */
export function inkedImage(img: HTMLImageElement, mode: ArtColor | undefined, swap = false): CanvasImageSource {
  const m = mode ?? "original";
  if (m === "original") return img;
  let per = cache.get(img);
  if (!per) cache.set(img, (per = new Map()));
  const k = keyOf(m, swap);
  const hit = per.get(k);
  if (hit) return hit;
  const cv = document.createElement("canvas");
  cv.width = img.naturalWidth || img.width;
  cv.height = img.naturalHeight || img.height;
  const c = cv.getContext("2d", { willReadFrequently: true })!;
  c.drawImage(img, 0, 0);
  const data = c.getImageData(0, 0, cv.width, cv.height);
  inkPixels(data.data, m, swap);
  c.putImageData(data, 0, 0);
  per.set(k, cv);
  return cv;
}

/** A lettering colour as it prints in `mode`. */
export function inkedColor(hex: string, mode: ArtColor | undefined): string {
  const m = mode ?? "original";
  if (m === "black_ink" || m === "white_ink") return INK_HEX[m];
  if (m === "original") return hex;
  const h = hex.replace("#", "");
  const r = Number.parseInt(h.slice(0, 2), 16);
  const g = Number.parseInt(h.slice(2, 4), 16);
  const b = Number.parseInt(h.slice(4, 6), 16);
  const y = Math.round(luma(r, g, b) * 255)
    .toString(16)
    .padStart(2, "0");
  return `#${y}${y}${y}`;
}

const urlCache = new WeakMap<HTMLImageElement, Map<string, string>>();

/** A small data URL of the inked art for the placement editor (at most `max` px wide). */
export function inkedPreviewUrl(img: HTMLImageElement, mode: ArtColor, swap = false, max = 900): string {
  let per = urlCache.get(img);
  if (!per) urlCache.set(img, (per = new Map()));
  const k = keyOf(mode, swap);
  const hit = per.get(k);
  if (hit) return hit;
  const src = inkedImage(img, mode, swap);
  const w0 = img.naturalWidth || img.width;
  const h0 = img.naturalHeight || img.height;
  const f = Math.min(1, max / Math.max(w0, h0));
  const cv = document.createElement("canvas");
  cv.width = Math.max(1, Math.round(w0 * f));
  cv.height = Math.max(1, Math.round(h0 * f));
  const c = cv.getContext("2d")!;
  c.imageSmoothingQuality = "high";
  c.drawImage(src, 0, 0, cv.width, cv.height);
  const url = cv.toDataURL("image/png");
  per.set(k, url);
  return url;
}
