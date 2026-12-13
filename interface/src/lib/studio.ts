/** Creative Studio workspace types (factory/src/idea_factory/api/studio.py, ADR 0025).
 *  The endpoints return plain objects; these types mirror them. */

import type { ArtColor } from "@/lib/artColor";

export type Role = "composition" | "subject" | "palette" | "typography" | "style";
export type Action = "generate" | "refine" | "variation";
export type ProductKey = "tee_back" | "hat_front" | "tumbler_wrap";
export type How = "direct" | "local" | "prompt" | "unsupported";

export interface Capability {
  label: string;
  how: How;
  note: string;
}

export interface BackendInfo {
  key: string;
  label: string;
  model: string;
  controls: Record<string, Capability>;
}

export interface ProductInfo {
  key: ProductKey;
  name: string;
  placement: string;
  width_in: number;
  height_in: number;
  area_evidence: string;
  area_note: string;
  processes: string[];
  wrap: boolean;
}

export interface StudioCapabilities {
  roles: Role[];
  role_use: Record<Role, string>;
  aspects: string[];
  backgrounds: string[];
  /** Design variants of one master (ADR 0036). */
  variants?: { key: string; label: string; changes: string; keeps: string }[];
  backends: BackendInfo[];
  products: ProductInfo[];
}

export interface DesignSummary {
  id: string;
  title: string;
  status: string;
  source_artwork_id: string | null;
  updated_at: string;
  versions: number;
  lead_image: string | null;
  lead_number: number | null;
}

export interface PaletteCheck {
  palette: string[];
  share_in_palette: number | null;
  passes?: boolean;
  off_palette: { hex: string; share: number }[];
}

export interface Controls {
  subject: string;
  composition: string;
  palette: string;
  palette_hex: string[];
  enforce_palette: boolean;
  typography: string;
  texture: string;
  aspect: string;
  background: string;
  keep: string;
  change: string;
  avoid: string;
  /** A design variant of the starting version (ADR 0036); empty for none. */
  variant?: string;
}

export interface Version {
  id: string;
  number: number;
  artwork_id: string;
  parent_version_id: string | null;
  pass_id: string | null;
  action: "source" | Action | "area_edit" | "layer_edit";
  label: string;
  checks: {
    palette?: PaletteCheck;
    palette_before?: PaletteCheck;
    local_steps?: { op: string; detail?: string }[];
    selection_share?: number;
    outside_unchanged?: boolean;
    outside_changed_pixels?: number;
    inside_changed_share?: number;
  };
  created_by: string;
  created_at: string;
  title: string;
  image: string;
  thumbnail: string;
  status: string;
  ip_basis: string;
  commercial_status: string;
  width: number | null;
  height: number | null;
  palette: { hex: string; share: number }[];
  controls: Partial<Controls> | null;
  refs: { role: Role; strength: number; label: string }[];
  instruction: string | null;
  backend: string | null;
  model: string | null;
  /** proposed: an area edit waiting for a decision; discarded: turned down (kept, hidden). */
  state: "proposed" | "accepted" | "discarded";
  decided_by: string | null;
  decided_at: string | null;
  mask: string | null;
}

export interface Reference {
  id: string;
  asset_id: string;
  artwork_id: string | null;
  role: Role;
  strength: number;
  note: string;
  active: boolean;
  label: string;
}

export interface PassSummary {
  id: string;
  action: Action | "area_edit";
  base_version_id: string | null;
  status: "ready" | "running" | "done" | "partial" | "failed";
  problems: string[];
  created_by: string;
  created_at: string;
  finished_at: string | null;
  outputs: number;
  base_number: number | null;
}

export interface FitCheck {
  machine: string;
  spec: string;
  evidence: string;
  level: "ok" | "problem" | "unknown";
  detail: string;
}

export interface ChainStep {
  does: string;
  types: string[];
  machines: { id: string; name: string; capability_class: string }[];
}

export interface Adaptation {
  id: string;
  purpose: "production" | "mockup";
  asset_id: string;
  operations: { op: string; effective_dpi?: number; art_in?: number[] }[];
  created_at: string;
}

export interface Layout {
  id: string;
  version_id: string;
  version_number: number;
  artwork_id: string;
  product: ProductKey;
  process: string;
  print_area: { width_in: number; height_in: number; diameter_in: number | null; evidence: string; note: string };
  placement: { scale: number; offset_x_in: number; offset_y_in: number; repeat: number };
  checks: { fit: FitCheck[]; chain: ChainStep[]; notes: string[]; equipment: { id: string; name: string; ownership: string }[] };
  status: "draft" | "approved" | "rejected";
  created_by: string;
  created_at: string;
  production: Adaptation[];
  mockups: Adaptation[];
}

export interface Design {
  id: string;
  title: string;
  brief: string;
  mode: string;
  status: string;
  lead_version_id: string | null;
  source: { id: string; title: string; image: string; status: string } | null;
  versions: Version[];
  references: Reference[];
  passes: PassSummary[];
  layouts: Layout[];
  arrangements: Arrangement[];
  layered?: LayeredDoc[];
  max_refs: number;
}

/** A saved layered artwork document (ADR 0028); its latest save is a version. */
export interface LayeredDoc {
  id: string;
  name: string;
  base_version_id: string;
  version_id: string;
  width: number;
  height: number;
  layer_count: number;
  saves: number;
  created_by: string;
  created_at: string;
  updated_by: string;
  updated_at: string;
  version_number: number;
  thumbnail: string;
  artwork_id: string;
}

/** A layer on a product (inches; x, y are the centre, from the print area's top-left). */
export interface ArrLayer {
  id: string;
  kind: "art" | "text";
  version_id?: string | null;
  x: number;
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

export interface Arrangement {
  id: string;
  product: ProductKey;
  name: string;
  print_area: { width_in: number; height_in: number };
  product_color: string;
  art_color?: ArtColor;
  art_color_swap?: boolean;
  layers: ArrLayer[];
  warnings: string[];
  production_asset_id: string | null;
  mockup_asset_id: string | null;
  created_by: string;
  created_at: string;
  updated_by: string;
  updated_at: string;
}

export interface AreaPreview {
  prompts: string[];
  capabilities: Record<string, Capability>;
  backend_label: string;
  model: string;
  note: string;
  selection: { share: number; bbox: number[] | null; width: number; height: number };
}

export interface Preview {
  action: Action;
  controls: Controls;
  refs: { role: Role; strength: number; label: string }[];
  prompts: string[];
  backend: string;
  backend_label: string;
  model: string;
  capabilities: Record<string, Capability>;
  count: number;
  note: string;
}

export interface ProcessOption {
  process: string;
  name: string;
  steps: ChainStep[];
  missing: string[];
  covered: boolean;
  capability_classes: string[];
  notes: string[];
}

export interface Spec {
  value: unknown;
  evidence: string;
  source?: string;
  note?: string;
}

export interface ProductOptions {
  product: ProductInfo & { default_diameter_in: number | null };
  processes: ProcessOption[];
  machines: Record<string, { name: string; type: string; ownership: string; specs: Record<string, Spec> }>;
  holdings: number;
}

export const EMPTY_CONTROLS: Controls = {
  subject: "",
  composition: "",
  palette: "",
  palette_hex: [],
  enforce_palette: false,
  typography: "",
  texture: "",
  aspect: "keep",
  background: "keep",
  keep: "",
  change: "",
  avoid: "",
};

export const ACTION_LABEL: Record<Action | "product" | "area_edit", string> = {
  area_edit: "Edit part of the artwork",
  generate: "Generate from brief",
  refine: "Refine this version",
  variation: "Create variations",
  product: "Apply to product",
};

export const HOW_LABEL: Record<How, string> = {
  direct: "Direct",
  local: "Applied locally",
  prompt: "In the prompt",
  unsupported: "Not supported",
};

/** Upload an image file as a reference (raw body; the API re-encodes it as PNG). */
export async function uploadReference(design: string, file: File, q: { actor: string; role: Role; strength: number; note?: string }) {
  const qs = new URLSearchParams({ actor: q.actor, role: q.role, strength: String(q.strength), note: q.note ?? "" });
  const res = await fetch(`/api/studio/designs/${design}/references/upload?${qs}`, {
    method: "POST",
    headers: { "Content-Type": file.type || "image/png", "X-Factory-Client": "command-center" },
    body: file,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const b = (await res.json()) as { detail?: unknown };
      if (typeof b.detail === "string") detail = b.detail;
    } catch {
      /* not JSON */
    }
    throw new Error(detail);
  }
  return (await res.json()) as Design;
}
