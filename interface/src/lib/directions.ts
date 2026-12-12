import type { S } from "./api";

export type Direction = S["DirectionView"];
export type DirectionIn = S["DirectionIn"];
export type Composed = S["Composed"];
export type Results = S["Results"];
export type ResultCardData = S["ResultCard"];
export type SloganList = S["SloganList"];
export type Reactions = S["Reactions"];
export type Preferences = S["LearnedPreferences"];
export type ProjectCreative = S["ProjectCreative"];
export type Starter = S["Starter"];

export type StartWay = "idea" | "references" | "surprise";
export type Variety = "close" | "balanced" | "explore";
export type Scope = "design" | "project" | "future";
export type Tag = "favorite" | "would_wear" | "too_generic" | "too_cluttered" | "wrong_style" | "weak_slogan";

export const GARMENTS: { key: NonNullable<DirectionIn["garments"]>[number]; label: string }[] = [
  { key: "oversized_tee", label: "Oversized tees" },
  { key: "tee", label: "Classic tees" },
  { key: "hoodie", label: "Hoodies" },
  { key: "crewneck", label: "Crewnecks" },
  { key: "long_sleeve", label: "Long sleeves" },
  { key: "tank", label: "Tanks" },
  { key: "hat", label: "Hats" },
];

export const PLACEMENTS: { key: NonNullable<DirectionIn["placement"]>; label: string }[] = [
  { key: "front_emblem_back_print", label: "Small front emblem + bold back print" },
  { key: "front_only", label: "Front print only" },
  { key: "back_only", label: "Back print only" },
  { key: "full_front", label: "Large full-front graphic" },
  { key: "artwork_only", label: "Artwork only (no garment yet)" },
];

export const LETTERING: { key: NonNullable<DirectionIn["lettering"]>; label: string; hint: string }[] = [
  { key: "separate", label: "Slogan set separately", hint: "The picture has no lettering; the slogan is its own text layer, so you can change either one." },
  { key: "in_art", label: "Lettering drawn into the art", hint: "Words can be part of the illustration (harder to change later)." },
  { key: "none", label: "No words", hint: "Pure illustration." },
];

export const VARIETY: { key: Variety; label: string; hint: string }[] = [
  { key: "close", label: "Stay close", hint: "Every piece near the brief and your references." },
  { key: "balanced", label: "Balanced", hint: "Clearly different takes, all recognisably this direction." },
  { key: "explore", label: "Explore further", hint: "Push each piece somewhere unexpected." },
];

export const TAGS: { key: Tag; label: string; good: boolean }[] = [
  { key: "favorite", label: "Favorite", good: true },
  { key: "would_wear", label: "Would wear this", good: true },
  { key: "too_generic", label: "Too generic", good: false },
  { key: "too_cluttered", label: "Too cluttered", good: false },
  { key: "wrong_style", label: "Wrong style", good: false },
  { key: "weak_slogan", label: "Weak slogan", good: false },
];

export const SCOPES: { key: Scope; label: string }[] = [
  { key: "design", label: "This design only" },
  { key: "project", label: "This project" },
  { key: "future", label: "Future batches" },
];

export const ELEMENTS: { key: "subject" | "style" | "composition" | "palette" | "slogan" | "mood"; label: string }[] = [
  { key: "subject", label: "Subject / character" },
  { key: "style", label: "Style" },
  { key: "composition", label: "Composition" },
  { key: "palette", label: "Colours" },
  { key: "slogan", label: "Slogan" },
  { key: "mood", label: "Mood" },
];

export const QUANTITIES = [1, 2, 3, 4, 6, 8, 12];

export const SHIRT_COLORS: { key: "washed_black" | "charcoal" | "gray"; label: string }[] = [
  { key: "washed_black", label: "washed black" },
  { key: "charcoal", label: "charcoal" },
  { key: "gray", label: "gray" },
];

/** The Front + Back try-on for one result, laid out the way the direction asks. */
export function tryOnUrl(o: { artworkId: string; title: string; slogan: string; sloganChosen?: boolean; placement: string; lettering: string; projectId: string | null; color?: string }): string {
  const p = new URLSearchParams({ new: "1" });
  const place = o.placement || "front_emblem_back_print";
  if (place === "front_emblem_back_print" || place === "artwork_only") {
    p.set("front", o.artworkId);
    p.set("front_placement", "center_chest");
    p.set("back", o.artworkId);
    p.set("back_placement", "full_back");
  } else if (place === "back_only") {
    p.set("back", o.artworkId);
    p.set("back_placement", "full_back");
  } else {
    p.set("front", o.artworkId);
    p.set("front_placement", "full_front");
  }
  // Words drawn into the art are already on it; only a separately set line (or one picked
  // to replace them) becomes its own headline.
  const separate = o.lettering === "separate" || (o.lettering === "in_art" && !!o.sloganChosen);
  if (o.slogan.trim() && separate) {
    p.set("headline", o.slogan.trim());
    // The words go on the side that carries the print.
    p.set("headline_side", p.has("back") ? "back" : "front");
  }
  p.set("color", o.color ?? "washed_black");
  p.set("name", `${o.title} tee`.slice(0, 120));
  if (o.projectId) p.set("project", o.projectId);
  return `/showcase?${p.toString()}`;
}

/** An empty direction for the editor. */
export function blankDirection(): DirectionIn {
  return {
    actor: "",
    name: "",
    art_styles: [],
    slogan_tone: "",
    garments: ["oversized_tee"],
    placement: "front_emblem_back_print",
    lettering: "separate",
    palette: [],
    reference_artwork_ids: [],
    reference_notes: "",
    avoid: [],
    avoid_areas: [],
    include_areas: [],
    equipment_preset_id: null,
    notes: "",
    variety: "balanced",
    quantity: 4,
  };
}

export function toInput(d: Direction): DirectionIn {
  return {
    actor: "",
    name: d.name,
    art_styles: d.art_styles,
    slogan_tone: d.slogan_tone,
    garments: d.garments as DirectionIn["garments"],
    placement: d.placement as DirectionIn["placement"],
    lettering: d.lettering as DirectionIn["lettering"],
    palette: d.palette,
    reference_artwork_ids: d.reference_artwork_ids,
    reference_notes: d.reference_notes,
    avoid: d.avoid,
    avoid_areas: d.avoid_areas,
    include_areas: d.include_areas,
    equipment_preset_id: d.equipment_preset_id,
    notes: d.notes,
    variety: d.variety as Variety,
    quantity: d.quantity,
  };
}
