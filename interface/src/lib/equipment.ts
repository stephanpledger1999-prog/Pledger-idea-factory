// Shapes returned by /api/equipment (ADR 0021). The endpoints return plain JSON objects, so
// these are written by hand; the request bodies come from the generated schema.
import type { S } from "@/lib/api";

export type EquipmentSelection = S["EquipmentSelection"];
export type EquipmentPick = S["EquipmentPick"];
export type Evidence = "verified" | "sourced" | "estimate" | "assumption" | "ai_generated" | "unknown";

export interface Spec {
  value: unknown;
  evidence: Evidence;
  source?: string;
  note?: string;
  verified_by?: string;
  verified_at?: string;
}

export interface EqType {
  slug: string;
  name: string;
  origin: string;
  processes: string[];
  models: number;
}
export interface EqCategory {
  slug: string;
  name: string;
  origin: string;
  synonyms: string[];
  types: EqType[];
}
export interface EqModel {
  id: string;
  name: string;
  manufacturer: string;
  model: string;
  variant: string;
  summary: string;
  type: string;
  type_name: string;
  category: string | null;
  category_name: string;
  processes: string[];
  status: "active" | "proposed" | "retired";
  ownership: "current" | "planned" | "future_experimental" | "outsourced" | "registry";
  price: Spec | null;
  evidence: Record<string, number>;
}
export interface Holding {
  id: string;
  model_id: string | null;
  type: string;
  type_name: string;
  label: string;
  capability_class: "current" | "planned" | "future_experimental" | "outsourced";
  verified_by: string | null;
  verified_at: string | null;
  supplier: string | null;
  supplier_verified_by: string | null;
  supplier_expires_at: string | null;
  purchase_price: number | null;
  price_evidence: Evidence | null;
  acquired_on: string | null;
  quantity: number;
  notes: string;
  status: "active" | "retired";
  updated_by: string;
  updated_at: string;
}
export interface Process {
  slug: string;
  name: string;
  category: string;
  food_safe: "no" | "conditional" | "unknown";
  art: Record<string, unknown>;
}
export interface Material {
  slug: string;
  name: string;
  family: string;
  hazards: string;
}
export interface EqRule {
  id: string;
  scope: "global" | "project" | "mode" | "brand";
  scope_ref: string;
  effect: "include" | "exclude";
  model_id: string | null;
  model_name: string | null;
  manufacturer: string | null;
  state: string;
  note: string;
  created_by: string;
  updated_at: string;
}
export interface EqPreset {
  id: string;
  name: string;
  description: string;
  selection: EquipmentSelection;
  updated_by: string;
  updated_at: string;
}
export interface Research {
  id: string;
  query: string;
  status: "queued" | "running" | "done" | "failed";
  model_id: string | null;
  requested_by: string;
  created_at: string;
  finished_at: string | null;
  detail: string | null;
}
export interface Overview {
  categories: EqCategory[];
  models: EqModel[];
  holdings: Holding[];
  processes: Process[];
  materials: Material[];
  relations: { from: string; to: string; kind: string; note: string }[];
  rules: EqRule[];
  presets: EqPreset[];
  research: Research[];
  spec_fields: { key: string; label: string }[];
  strategies: { key: EquipmentSelection["strategy"]; label: string }[];
}
export interface MaterialRule {
  id: string;
  process_slug: string | null;
  equipment_type_slug: string | null;
  material_slug: string;
  verdict: "compatible" | "conditional" | "incompatible" | "prohibited";
  reason: string;
  conditions: string;
  evidence: Evidence;
  source_url: string | null;
  source_title: string | null;
  verified_by: string | null;
  origin: string;
  material?: string;
  process?: string | null;
  type_name?: string | null;
}
export interface Opportunity {
  name: string;
  model_id: string | null;
  type_slug: string;
  ownership: string;
  processes: string[];
  ideas_requiring: { idea_id: string; title: string; status: string }[];
  ideas_unlocked: { idea_id: string; title: string; status: string }[];
  artwork: { id: string; title: string }[];
  brands: { id: string; name: string }[];
  markets: Record<string, number>;
  complementary: { process: string; note: string; owned: string[] }[];
  acquisition_cost: Spec | null;
  operating_costs: Spec;
  production_capacity: Spec;
  versatility: { processes: number; compatible_materials: number };
  profitability: { value: unknown; evidence: string; note?: string };
  outsourcing_savings: { value: unknown; evidence: string; note: string };
  expansion: string[];
  evidence: Record<string, unknown>;
  demand: string;
  score: number;
  score_basis: string;
}
export interface ModelDetail extends EqModel {
  specs: Record<string, Spec>;
  documentation: { title: string; url: string; kind?: string }[];
  origin: string;
  created_by: string;
  updated_by: string;
  updated_at: string;
  history: { field: string; old: Spec | null; new: Spec | null; by: string; at: string }[];
  material_rules: MaterialRule[];
  holdings: { id: string; label: string; capability_class: string; verified: boolean }[];
  related: {
    ideas: { id: string; title: string; role: string; requirement: string; fit: string }[];
    artwork: { id: string; title: string; process: string; level: string }[];
    brands: { id: string; name: string }[];
  };
  opportunity: Opportunity;
}
export interface Plan {
  id: string;
  version: number;
  run_id: string | null;
  strategy: string;
  plan: Record<string, unknown>;
  checks: { status: string; findings: { kind: string; level: string; message: string; source?: string; evidence?: string }[] };
  status: string;
  created_by: string;
  created_at: string;
  authorized_by: string | null;
  /** The check run again now; differs from `status` when equipment or rules changed. */
  current_status: string;
  stale: boolean;
}

export const EVIDENCE_LABEL: Record<Evidence, string> = {
  verified: "verified by a person",
  sourced: "from a cited source",
  estimate: "estimate",
  assumption: "assumption",
  ai_generated: "AI-generated, unverified",
  unknown: "unknown",
};

export const EVIDENCE_TONE: Record<Evidence, "ok" | "gold" | "warn" | "bad" | "plain"> = {
  verified: "ok",
  sourced: "gold",
  estimate: "warn",
  assumption: "warn",
  ai_generated: "bad",
  unknown: "plain",
};

export const OWNERSHIP_LABEL: Record<string, string> = {
  current: "owned (verified)",
  planned: "planned purchase",
  future_experimental: "future / experimental",
  outsourced: "outsourced / partner",
  registry: "not owned",
};

export const STATUS_TONE: Record<string, "ok" | "gold" | "warn" | "bad" | "plain"> = {
  compatible_verified: "ok",
  compatible_unverified: "gold",
  unknown: "warn",
  outside_selection: "warn",
  incompatible: "bad",
  unsafe: "bad",
};

export function specText(s: Spec | null | undefined): string {
  if (!s || s.value === null || s.value === undefined) return "unknown";
  if (typeof s.value === "string" || typeof s.value === "number") return String(s.value);
  if (Array.isArray(s.value)) return s.value.join(", ");
  return Object.entries(s.value as Record<string, unknown>)
    .map(([k, v]) => `${k.replaceAll("_", " ")}: ${String(v)}`)
    .join("; ");
}
