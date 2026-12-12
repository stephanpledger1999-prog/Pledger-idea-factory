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

/** The nine interpretation methods (advanced). Empty = rotate through what the
 *  Interpretation setting allows. */
export const METHODS: { key: string; label: string; hint: string }[] = [
  { key: "literal", label: "Literal", hint: "The subject itself, with a real idea behind it." },
  { key: "symbolic", label: "Symbolic", hint: "One symbol or emblem that carries the meaning." },
  { key: "metaphorical", label: "Metaphorical", hint: "The idea shown as something else that shares its essence." },
  { key: "psychological", label: "Psychological", hint: "The inner state: focus, doubt, obsession, calm." },
  { key: "mythological", label: "Mythological", hint: "Myth, legend or archetype: a fallen knight rising." },
  { key: "abstract", label: "Abstract", hint: "Form, rhythm and texture alone." },
  { key: "narrative", label: "Narrative", hint: "One moment of a story the viewer completes." },
  { key: "atmospheric", label: "Atmospheric", hint: "Mood, light, weather and silence." },
  { key: "minimalist", label: "Minimalist", hint: "One mark or shape, lots of space." },
];

/** "Symbolic · Mature · Bold" for a card or a summary line. */
export function lookLine(c: Partial<Controls> | null | undefined): string {
  if (!c) return "";
  return CONTROLS.map((d) => {
    const v = c[d.key];
    const level = d.levels.find((l) => l.key === v);
    if (!level) return "";
    return d.key === "interpretation" ? level.label : `${d.label.replace("Art maturity", "Maturity")} ${level.label.toLowerCase()}`;
  })
    .filter(Boolean)
    .join(" · ");
}

export function sameControls(a: Partial<Controls> | null | undefined, b: Partial<Controls> | null | undefined): boolean {
  return CONTROLS.every((d) => (a?.[d.key] ?? null) === (b?.[d.key] ?? null));
}
