import { get, send, type S } from "./api";

export type Blend = S["StyleBlend"];
export type Pick = S["StylePick"];
export type StyleView = S["StyleView"];
export type Library = S["Library"];
export type BlendPreview = S["BlendPreview"];
export type Recommendation = S["Recommendation"];
export type StylePreset = S["PresetView"];
export type Extraction = S["Extraction"];
export type Remembered = S["Remembered"];
export type Conflict = S["Conflict"];
export type Suggestion = S["StyleSuggestion"];

export const EMPTY_BLEND: Blend = { picks: [], primary: "", palette: [], note: "", custom: [] };

/** Up to 12 styles in one blend (the engine's limit). */
export const MAX_PICKS = 12;

/** Colour treatments that need named colours. */
export const PALETTE_KEYS = new Set(["custom_palette", "color_accents", "limited_palette", "two_tone", "single_ink", "monochromatic"]);

/** Read anything stored as a blend (direction, run config, preset) into a full blend. */
export function asBlend(v: unknown): Blend {
  const o = (v && typeof v === "object" ? v : {}) as Partial<Blend>;
  return {
    picks: Array.isArray(o.picks)
      ? o.picks
          .filter((p): p is Pick => !!p && typeof (p as Pick).key === "string")
          .map((p) => ({ key: p.key, influence: typeof p.influence === "number" ? p.influence : 60, locked: !!p.locked, excluded: !!p.excluded }))
      : [],
    primary: typeof o.primary === "string" ? o.primary : "",
    palette: Array.isArray(o.palette) ? o.palette.filter((c) => typeof c === "string") : [],
    note: typeof o.note === "string" ? o.note : "",
    custom: Array.isArray(o.custom) ? o.custom : [],
  };
}

export const isEmpty = (b: Blend | null | undefined) => !b || !(b.picks ?? []).some((p) => !p.excluded && p.influence > 0);

/** Stable comparison key: order of picks does not matter. */
export function blendKey(b: Blend | null | undefined): string {
  const x = asBlend(b);
  return JSON.stringify({ ...x, picks: [...(x.picks ?? [])].sort((a, c) => a.key.localeCompare(c.key)), custom: [] });
}

export const sameBlend = (a: Blend | null | undefined, b: Blend | null | undefined) => blendKey(a) === blendKey(b);

export function hasPick(b: Blend, key: string) {
  return (b.picks ?? []).some((p) => p.key === key);
}

export function togglePick(b: Blend, key: string): Blend {
  const picks = b.picks ?? [];
  if (hasPick(b, key)) return removePick(b, key);
  if (picks.length >= MAX_PICKS) return b;
  // The first style chosen leads, the next ones support it.
  const influence = picks.length === 0 ? 75 : 50;
  return { ...b, picks: [...picks, { key, influence, locked: false, excluded: false }], primary: b.primary || key };
}

export function removePick(b: Blend, key: string): Blend {
  const picks = (b.picks ?? []).filter((p) => p.key !== key);
  return { ...b, picks, primary: b.primary === key ? "" : b.primary };
}

export function updatePick(b: Blend, key: string, change: Partial<Pick>): Blend {
  const picks = (b.picks ?? []).map((p) => (p.key === key ? { ...p, ...change } : p));
  let primary = b.primary;
  if (change.excluded && primary === key) primary = "";
  return { ...b, picks, primary };
}

export function setPrimary(b: Blend, key: string): Blend {
  return { ...b, primary: b.primary === key ? "" : key, picks: (b.picks ?? []).map((p) => (p.key === key ? { ...p, excluded: false } : p)) };
}

/** Apply a conflict suggestion: add a style, or swap one style for another. */
export function applySuggestion(b: Blend, s: Suggestion): Blend {
  if (s.kind === "remove") return removePick(b, s.key);
  let next = b;
  if (s.kind === "swap" && s.replaces) {
    const old = (b.picks ?? []).find((p) => p.key === s.replaces);
    next = removePick(b, s.replaces);
    if (!hasPick(next, s.key)) next = { ...next, picks: [...(next.picks ?? []), { key: s.key, influence: old?.influence ?? 50, locked: false, excluded: false }] };
    if (b.primary === s.replaces) next = { ...next, primary: s.key };
    return next;
  }
  return hasPick(b, s.key) ? b : togglePick(b, s.key);
}

export function influenceWord(v: number) {
  if (v >= 80) return "leads";
  if (v >= 55) return "strong";
  if (v >= 30) return "supporting";
  if (v > 0) return "a touch";
  return "off";
}

// ---- API ------------------------------------------------------------------------------

export const loadLibrary = (person?: string) => get<Library>("/visual-styles", { person: person || undefined });
export const previewBlend = (blend: Blend) => send<BlendPreview>("POST", "/visual-styles/preview", { blend });
export const surprise = (blend: Blend, seed?: number) => send<BlendPreview>("POST", "/visual-styles/surprise", { blend, seed: seed ?? null });
export const recommend = (body: Record<string, unknown>) => send<Recommendation>("POST", "/visual-styles/recommend", body);
export const setFavorite = (key: string, favorite: boolean, actor: string) => send("PUT", `/visual-styles/${key}/favorite`, { favorite, actor });
export const addCustom = (name: string, description: string, actor: string, category?: string) =>
  send<StyleView>("POST", "/visual-styles/custom", { name, description, actor, category: category || null });
export const retireCustom = (key: string, actor: string) => send("POST", `/visual-styles/custom/${key}/retire`, { actor });
export const listPresets = () => get<StylePreset[]>("/style-presets");
export const savePreset = (body: Record<string, unknown>, id?: string) => (id ? send<StylePreset>("PUT", `/style-presets/${id}`, body) : send<StylePreset>("POST", "/style-presets", body));
export const archivePreset = (id: string, actor: string) => send("POST", `/style-presets/${id}/archive`, { actor });
export const remembered = (params: Record<string, string | undefined>) => get<Remembered>("/visual-styles/remembered", params);
export const remember = (scope: "person" | "project" | "collection" | "brand", blend: Blend, actor: string, scopeId?: string) =>
  send<Remembered>("PUT", "/visual-styles/remembered", { scope, scope_id: scopeId ?? null, blend, actor });
export const extractStyles = (assetId: string, actor: string) => send<S["Job"]>("POST", "/visual-styles/extract", { asset_id: assetId, actor });
export const extractions = (assetId: string) => get<Extraction[]>("/visual-styles/extractions", { asset_id: assetId });
export const makeThumbnails = (actor: string, count = 6, styleKeys: string[] = []) => send<S["Job"]>("POST", "/visual-styles/thumbnails", { actor, count, style_keys: styleKeys });
