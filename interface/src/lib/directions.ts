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
export type Scope = S["Reaction"]["scope"];
export type Tag = S["Reaction"]["tag"];
export type Controls = S["ArtControls"];
export type ReferenceTrait = S["ReferenceTraitIn"];
export type ReferenceTraitView = S["ReferenceTraitView"];
export type Aspect = ReferenceTrait["aspects"] extends (infer A)[] | undefined ? A : never;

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

/** Quick feedback beside every result. `good` ones say "more of this"; the rest say what to
 * change. The first row is always shown; the rest open with "More feedback". */
export const TAGS: { key: Tag; label: string; good: boolean; first?: boolean }[] = [
  { key: "favorite", label: "Favorite", good: true, first: true },
  { key: "would_wear", label: "Would wear this", good: true, first: true },
  { key: "more_like_this", label: "More like this", good: true, first: true },
  { key: "too_literal", label: "Too literal", good: false, first: true },
  { key: "too_cartoony", label: "Too cartoony", good: false, first: true },
  { key: "too_generic", label: "Too generic", good: false, first: true },
  { key: "too_childish", label: "Too childish", good: false },
  { key: "too_cluttered", label: "Too busy", good: false },
  { key: "too_simple", label: "Too simple", good: false },
  { key: "too_much_gym", label: "Too much gym imagery", good: false },
  { key: "needs_symbolism", label: "Needs more symbolism", good: false },
  { key: "more_mature", label: "More mature", good: false },
  { key: "more_artistic", label: "More artistic", good: false },
  { key: "wrong_style", label: "Wrong style", good: false },
  { key: "weak_slogan", label: "Weak slogan", good: false },
];

export const SCOPES: { key: Scope; label: string; hint: string }[] = [
  { key: "design", label: "This design", hint: "Used only when refining this one piece." },
  { key: "project", label: "This collection", hint: "Steers new work in this project only." },
  { key: "direction", label: "This direction", hint: "Steers every batch made from this creative direction." },
  { key: "future", label: "Everything", hint: "Steers all your new work, whatever the direction." },
];

/** What a person can like about a reference image (ADR 0033). */
export const ASPECTS: { key: Aspect; label: string }[] = [
  { key: "illustration_style", label: "Illustration style" },
  { key: "composition", label: "Composition" },
  { key: "typography", label: "Typography" },
  { key: "palette", label: "Colour palette" },
  { key: "character_design", label: "Character design" },
  { key: "texture", label: "Texture" },
  { key: "mood", label: "Mood" },
  { key: "placement", label: "Artwork placement" },
  { key: "detail_level", label: "Level of detail" },
  { key: "text_placement", label: "Text placement" },
  { key: "symbolism", label: "Symbolism" },
  { key: "print_feel", label: "Print feel" },
  { key: "readability", label: "Readability" },
  { key: "commercial_feel", label: "Commercial feel" },
];

export const TYPE_LAYOUTS: { key: NonNullable<DirectionIn["type_layout"]>; label: string; hint: string }[] = [
  { key: "above", label: "Slogan above or below the art", hint: "The classic layout: words and picture side by side." },
  { key: "behind", label: "Slogan behind the art", hint: "Big lettering with the figure overlapping it, like premium streetwear backs." },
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
export function tryOnUrl(o: {
  artworkId: string;
  title: string;
  slogan: string;
  sloganChosen?: boolean;
  placement: string;
  lettering: string;
  projectId: string | null;
  color?: string;
  typeLayout?: string;
  /** A front emblem made for a back piece: emblem on the chest, its back piece on the back. */
  pairWith?: string | null;
}): string {
  const p = new URLSearchParams({ new: "1" });
  const place = o.placement || "front_emblem_back_print";
  if (o.pairWith) {
    p.set("front", o.artworkId);
    p.set("front_placement", "left_chest");
    p.set("back", o.pairWith);
    p.set("back_placement", "full_back");
  } else if (place === "front_emblem_back_print" || place === "artwork_only") {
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
    if (o.typeLayout === "behind") p.set("headline_layout", "behind");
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
    controls: { interpretation: "symbolic" },
    interpretations: [],
    audience: "",
    subject_matter: "",
    meaning: "",
    avoid_look: [],
    reference_traits: [],
    reference_guidance: "",
    type_layout: "above",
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
    controls: d.controls,
    interpretations: d.interpretations as DirectionIn["interpretations"],
    audience: d.audience,
    subject_matter: d.subject_matter,
    meaning: d.meaning,
    avoid_look: d.avoid_look,
    reference_traits: d.reference_traits.map((t) => ({ kind: t.kind, id: t.id, aspects: t.aspects, guidance: t.guidance })),
    reference_guidance: d.reference_guidance,
    type_layout: d.type_layout as DirectionIn["type_layout"],
    // Kept as saved, so editing anything else never drops the direction's styles.
    style_blend: (d.style_blend ?? {}) as DirectionIn["style_blend"],
  };
}
