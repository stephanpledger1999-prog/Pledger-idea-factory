import type { Controls } from "./directions";

/** The six simple art direction settings (ADR 0033), in plain words. */
export type ControlKey = keyof Controls;

export interface ControlLevel {
  key: string;
  label: string;
  hint: string;
}

export interface ControlDef {
  key: ControlKey;
  label: string;
  hint: string;
  /** Can be left open (maturity, intensity, detail) or off (gym, anime): `null`. */
  optional: string | null;
  levels: ControlLevel[];
}

export const CONTROLS: ControlDef[] = [
  {
    key: "interpretation",
    label: "Interpretation",
    hint: "How directly the art shows the idea.",
    optional: null,
    levels: [
      { key: "literal", label: "Literal", hint: "Shows the thing itself: a lifter, a barbell, the words' scene." },
      { key: "symbolic", label: "Symbolic", hint: "Shows what it means: a cracked crown, a lone knight, a burden carried." },
      { key: "abstract", label: "Abstract", hint: "Shape, texture and mood carry the idea; no clear subject needed." },
    ],
  },
  {
    key: "maturity",
    label: "Art maturity",
    hint: "How grown-up the look is.",
    optional: "Open",
    levels: [
      { key: "playful", label: "Playful", hint: "Fun, friendly, cartoon energy welcome." },
      { key: "balanced", label: "Balanced", hint: "Grown-up but approachable; nothing childish." },
      { key: "mature", label: "Mature", hint: "Serious and adult: real proportions, gravity, nothing cute." },
    ],
  },
  {
    key: "intensity",
    label: "Visual intensity",
    hint: "How loud it is from across a room.",
    optional: "Open",
    levels: [
      { key: "subtle", label: "Subtle", hint: "Quiet, low contrast; rewards a closer look." },
      { key: "bold", label: "Bold", hint: "Strong contrast and a clear silhouette." },
      { key: "extreme", label: "Extreme", hint: "Maximum drama: hard light, violent contrast." },
    ],
  },
  {
    key: "detail",
    label: "Detail",
    hint: "How much linework and ornament.",
    optional: "Open",
    levels: [
      { key: "minimal", label: "Minimal", hint: "Few clean shapes and lots of empty space." },
      { key: "detailed", label: "Detailed", hint: "Rich where it matters, calm elsewhere." },
      { key: "intricate", label: "Intricate", hint: "Dense engraved linework and hatching." },
    ],
  },
  {
    key: "gym_imagery",
    label: "Gym imagery",
    hint: "How much training gear or gym scenes appear.",
    optional: "Doesn't apply",
    levels: [
      { key: "none", label: "None", hint: "No equipment or gyms; the link to training is the meaning and the slogan." },
      { key: "subtle", label: "Subtle", hint: "At most one small insider detail, like chalk or a worn plate." },
      { key: "prominent", label: "Prominent", hint: "Training can be the subject, drawn accurately; never cartoon gear." },
    ],
  },
  {
    key: "anime_influence",
    label: "Anime influence",
    hint: "How much it looks like manga or anime.",
    optional: "Doesn't apply",
    levels: [
      { key: "subtle", label: "Subtle", hint: "A hint of manga linework; otherwise its own style." },
      { key: "recognizable", label: "Recognizable", hint: "Clearly manga-inspired ink and figures, original and mature." },
      { key: "full_manga", label: "Full manga", hint: "Screentone, speed lines and panels, original characters only." },
    ],
  },
];

/** Creative ambition (ADR 0038): how far the art reaches. `null` = from the output
 *  (statement for garment graphics, minimalist for logos and emblems, artistic otherwise). */
export const AMBITIONS: { key: NonNullable<Controls["ambition"]>; label: string; hint: string }[] = [
  { key: "minimalist", label: "Minimalist", hint: "One strong mark or silhouette. For logos, small emblems and when you want restraint." },
  { key: "commercial", label: "Commercial", hint: "Broad appeal, instantly readable, a subject people buy without an explanation." },
  { key: "artistic", label: "Artistic", hint: "A crafted illustration with a real subject, mood and point of view." },
  { key: "imaginative", label: "Highly imaginative", hint: "Surreal or mythic: scenes that could not exist, drawn convincingly." },
  { key: "experimental", label: "Experimental", hint: "Takes creative risks with form, medium and composition." },
  { key: "statement", label: "Statement piece", hint: "Premium back-print art: a powerful subject, real emotion, dense craft." },
];

export type DialKey = keyof NonNullable<Controls["dials"]>;

/** The eight ambition dials, 1 (low) to 5 (high); unset = from the ambition level. */
export const DIALS: { key: DialKey; label: string; low: string; high: string }[] = [
  { key: "complexity", label: "Visual complexity", low: "Few elements", high: "Layered scene" },
  { key: "emotional_depth", label: "Emotional depth", low: "Light", high: "Heavy, precise emotion" },
  { key: "symbolism", label: "Symbolism", low: "Plain", high: "Layered meaning" },
  { key: "realism", label: "Realism", low: "Stylised", high: "Realistic anatomy and materials" },
  { key: "darkness", label: "Darkness", low: "Bright", high: "Dark" },
  { key: "drama", label: "Dramatic intensity", low: "Calm", high: "Decisive, dramatic moment" },
  { key: "artistic_detail", label: "Artistic detail", low: "Clean", high: "Dense craft" },
  { key: "creative_risk", label: "Creative risk", low: "Safe", high: "Bold risks" },
];

/** The nine interpretation methods (advanced). Empty = rotate through what the
 *  Interpretation setting allows. */
export const METHODS: { key: string; label: string; hint: string }[] = [
  { key: "literal", label: "Literal", hint: "The subject itself, with a real idea behind it." },
  { key: "symbolic", label: "Symbolic", hint: "A compelling subject charged with symbols, never a lone object." },
  { key: "metaphorical", label: "Metaphorical", hint: "The idea shown as something else that shares its essence." },
  { key: "psychological", label: "Psychological", hint: "The inner state: focus, doubt, obsession, calm." },
  { key: "mythological", label: "Mythological", hint: "Myth, legend or archetype: a fallen knight rising." },
  { key: "abstract", label: "Abstract", hint: "Form, rhythm and texture alone." },
  { key: "narrative", label: "Narrative", hint: "One moment of a story the viewer completes." },
  { key: "atmospheric", label: "Atmospheric", hint: "Mood, light and weather around a subject that holds the eye." },
  { key: "minimalist", label: "Minimalist", hint: "One mark or shape, lots of space. Best for logos and emblems." },
];

/** "Symbolic · Mature · Bold" for a card or a summary line. */
export function lookLine(c: Partial<Controls> | null | undefined): string {
  if (!c) return "";
  const ambition = AMBITIONS.find((a) => a.key === c.ambition)?.label;
  return [ambition ?? "", ...CONTROLS.map((d) => {
    const v = c[d.key];
    const level = d.levels.find((l) => l.key === v);
    if (!level) return "";
    return d.key === "interpretation" ? level.label : `${d.label.replace("Art maturity", "Maturity")} ${level.label.toLowerCase()}`;
  })]
    .filter(Boolean)
    .join(" · ");
}

export function sameControls(a: Partial<Controls> | null | undefined, b: Partial<Controls> | null | undefined): boolean {
  return (
    CONTROLS.every((d) => (a?.[d.key] ?? null) === (b?.[d.key] ?? null)) &&
    (a?.ambition ?? null) === (b?.ambition ?? null) &&
    DIALS.every((d) => (a?.dials?.[d.key] ?? null) === (b?.dials?.[d.key] ?? null))
  );
}
