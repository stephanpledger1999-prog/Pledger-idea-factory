/** Artwork DNA (ADR 0035): shapes and small helpers shared by the panel and the DNA page. */

import { get } from "@/lib/api";

export type Item = { label: string; share: number; confidence?: number | null; evidence?: string; locked?: boolean; style_id?: string };
export type Intensity = { value: number; confidence?: number | null; evidence?: string; locked?: boolean };
export type Profile = {
  version?: string;
  summary?: string;
  distributions: Record<string, Item[]>;
  intensities: Record<string, Intensity>;
  excluded?: Record<string, string[]>;
  guidelines?: { typography?: string; color?: string; emotion?: string; notes?: string };
  locked_categories?: string[];
  manufacturing?: { methods?: { method: string; verdict: string; why?: string }[]; notes?: string };
  brief_match?: { followed?: string[]; deviated?: string[]; unrequested?: string[]; note?: string };
};

export type Meta = {
  version: string;
  distributions: { key: string; label: string; beginner: boolean; hint: string }[];
  intensities: { key: string; label: string; hint: string }[];
  measured: { key: string; label: string; hint: string }[];
  groups: { key: string; label: string; categories: string[]; intensities: string[] }[];
  change_only: { key: string; label: string }[];
  fidelity: { key: string; label: string; hint: string }[];
  default_keep: string[];
  default_change: string[];
};

export type ProfileView = {
  id: string;
  name: string;
  description: string;
  kind: string;
  artwork_id: string | null;
  project_id: string | null;
  brand_id: string | null;
  person: string | null;
  sources: unknown[];
  profile: Profile;
  conflicts: Conflict[];
  signature: boolean;
  revision: number;
  status: string;
  created_by: string;
  created_at: string;
  updated_by: string;
  updated_at: string;
};

export type Observed = {
  id: string;
  profile: Profile;
  measured: Record<string, number | string | null | unknown>;
  brief_text: string;
  requested: boolean;
  backend: string;
  model: string | null;
  created_by: string;
  created_at: string;
};

export type Comparison = {
  rows: { category?: string; intensity?: string; label: string; requested: number | null; observed: number | null; verdict: string; evidence?: string }[];
  followed: number;
  deviated: number;
  similarity: number;
  note: string;
};

export type Lineage = {
  made_from: {
    generation_id: string;
    source_artwork_id: string | null;
    source_title: string | null;
    keep: string[];
    change: string[];
    fidelity: string;
    run_id: string | null;
    comparison: Comparison | null;
    created_at: string;
    profile_id: string | null;
    profile_name: string | null;
    blended_from: { name: string; artwork_id: string | null }[];
  }[];
  used_for: { generation_id: string; run_id: string | null; fidelity: string; created_at: string; artworks: { artwork_id: string; title: string }[] }[];
};

export type ArtworkDna = {
  artwork_id: string;
  title: string;
  image: string | null;
  ip_basis: string;
  observed: Observed | null;
  edited: ProfileView | null;
  effective: Profile | null;
  effective_source: "edited" | "observed" | null;
  history: { id: string; created_at: string; backend: string; created_by: string }[];
  lineage: Lineage;
  revisions: Revision[];
};

export type Revision = { revision: number; note: string; created_by: string; created_at: string };
export type Conflict = { kind: string; key: string; label: string; detail?: string; options: string[]; values?: unknown[] };
export type Source = { artwork_id?: string; profile_id?: string };
export type Analysed = { artwork_id: string; title: string; top: string[]; image: string | null };

let metaCache: Promise<Meta> | null = null;
/** The categories and labels never change while the app runs, so they load once. */
export function loadMeta(): Promise<Meta> {
  metaCache ??= get<Meta>("/dna/meta").catch((e) => {
    metaCache = null;
    throw e;
  });
  return metaCache;
}

/** Whole-number shares summing to 100; locked items keep their share (largest remainder). */
export function normalize(items: Item[]): Item[] {
  if (items.length === 0) return items;
  // Everything locked: scale all of them, as the server does, so what is shown is what is saved.
  if (items.every((i) => i.locked)) return normalize(items.map((i) => ({ ...i, locked: false }))).map((i, n) => ({ ...i, locked: items[n]?.locked }));
  const locked = items.filter((i) => i.locked);
  const lockedSum = Math.min(100, locked.reduce((s, i) => s + Math.max(0, i.share), 0));
  const free = items.filter((i) => !i.locked);
  const room = 100 - lockedSum;
  const freeSum = free.reduce((s, i) => s + Math.max(0, i.share), 0);
  const raw = free.map((i) => (freeSum > 0 ? (Math.max(0, i.share) / freeSum) * room : room / free.length));
  const floors = raw.map(Math.floor);
  let left = Math.round(room - floors.reduce((a, b) => a + b, 0));
  const order = raw.map((r, n) => [r - Math.floor(r), n] as const).sort((a, b) => b[0] - a[0]);
  for (const [, n] of order) {
    if (left <= 0) break;
    floors[n] = (floors[n] ?? 0) + 1;
    left -= 1;
  }
  let k = 0;
  return items.map((i) => (i.locked ? { ...i, share: Math.round(i.share) } : { ...i, share: floors[k++] ?? 0 }));
}

/** Set one item's share and spread the difference over the unlocked others. */
export function setShare(items: Item[], index: number, share: number): Item[] {
  // Never more than what the other locked items leave free.
  const lockedOthers = items.reduce((s, i, n) => s + (n !== index && i.locked ? Math.max(0, i.share) : 0), 0);
  const budget = 100 - Math.min(100, lockedOthers);
  // With no unlocked item to take up the difference, the share is whatever is left.
  const canAbsorb = items.some((i, n) => n !== index && !i.locked);
  const v = canAbsorb ? Math.max(0, Math.min(budget, Math.round(share))) : budget;
  const others = items.map((i, n) => (n === index ? { ...i, share: v, locked: true } : i));
  const out = normalize(others);
  return out.map((i, n) => (n === index ? { ...i, share: v, locked: items[index]?.locked } : i));
}

export const pct = (n: number | null | undefined) => (n == null ? "–" : `${Math.round(n)}%`);

export function confidenceWord(c: number | null | undefined) {
  if (c == null) return "unrated";
  return c >= 0.75 ? "high confidence" : c >= 0.5 ? "medium confidence" : "low confidence";
}

export const VERDICT_TONE: Record<string, "ok" | "warn" | "bad" | "plain"> = {
  strong: "ok",
  present: "ok",
  close: "ok",
  "weaker than asked": "warn",
  higher: "warn",
  lower: "warn",
  missing: "bad",
};
