// Concept boards (ADR 0039): concepts to choose, combine, explore and refine before
// anything is drawn. The API answers plain JSON; these are its shapes.

export type BoardCard = {
  name: string;
  visual: string;
  human_experience: string;
  artistic_direction: string;
  audience_connection: string;
  hidden_meaning: string;
  typography: string;
  why_wear: string;
  lens: string;
  lens_label: string;
  hero_subject?: string;
  subject_study?: Record<string, string> | null;
};

export type BoardConcept = {
  id: string;
  title: string;
  concept: Record<string, unknown>;
  review: Record<string, unknown> | null;
  score: number | null;
  state: "shown" | "more" | "chosen" | "rejected";
  rank: number | null;
  origin: { kind?: string; from?: string[]; note?: string; by?: string; reading?: Reading };
  artwork_id: string | null;
  artwork_title: string | null;
  card: BoardCard;
};

export type Reading = {
  intent: string;
  changes: string[];
  preserve: string[];
  lasting: { statement: string; scope: string }[];
  revision_only: string;
};

export type Remembered = {
  id: string;
  scope: string;
  statement: string;
  source_text: string;
  actor: string;
  created_at: string;
  where?: string;
};

export type BoardDetail = {
  board: {
    id: string;
    title: string;
    status: string;
    run_id: string | null;
    brand_id: string | null;
    brand: string | null;
    study: { audience?: string; experiences?: string[]; intent?: string; profile?: string };
    created_by: string;
    created_at: string;
  };
  concepts: BoardConcept[];
  remembered: Remembered[];
  draw_runs: { id: string; status: string; created_at: string }[];
};

export type BoardSummary = {
  id: string;
  title: string;
  status: string;
  created_by: string;
  created_at: string;
  brand: string | null;
  shown: number;
  chosen: number;
  drawn: number;
  total: number;
};

export const SUBJECT_LABEL: Record<string, string> = {
  physique: "Body",
  gender_expression: "Masculinity / femininity",
  allure: "Allure",
  expression: "Expression",
  gaze: "Gaze",
  hands: "Hands",
  posture: "Posture",
  drapery: "Drapery",
  camera: "Camera",
  material: "Material",
  vulnerability: "Vulnerability",
  backstory: "Backstory",
  before: "Just before",
  after: "Just after",
};

// Examples for the refine box: what people usually ask for.
export const REFINE_EXAMPLES = [
  "Less literal",
  "More emotionally damaged",
  "Sexier and more feminine",
  "Make it darker without changing the composition",
  "Less fantasy",
  "Make it something women relate to",
  "Keep the pose, change the story",
];

export const ORIGIN_LABEL: Record<string, string> = {
  refine: "Refined",
  explore: "Explored from",
  combine: "Combined from",
};
