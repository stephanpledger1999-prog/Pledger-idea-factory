/** Brand Studio (ADR 0037): shapes returned by /api/brand-studio and small helpers. */

import { get, send } from "@/lib/api";

export type SectionVersion = { version: number; content: Content; source: string; note: string; by: string; at: string };
export type Content = { text?: string; items?: string[]; swatches?: Swatch[]; fonts?: Font[] };
export type Swatch = { hex: string; name: string; role: string };
export type Font = { role: string; family: string; notes: string };
export type Section = {
  key: string;
  label: string;
  kind: "text" | "longtext" | "list" | "palette" | "fonts";
  help: string;
  group: string;
  version: number | null;
  content: Content | null;
  locked: boolean;
  locked_by: string | null;
  versions: SectionVersion[];
};
export type AssetVersion = {
  version: number;
  asset_id: string | null;
  artwork_id: string | null;
  data: Record<string, unknown>;
  source: string;
  note: string;
  by: string;
  at: string;
  width: number | null;
  height: number | null;
};
export type BrandAsset = {
  id: string;
  role: string;
  role_label: string;
  name: string;
  notes: string;
  preserve: string;
  official_version: number | null;
  status: string | null;
  locked: boolean;
  official: AssetVersion | null;
  versions: AssetVersion[];
};
export type Member = {
  member_id: string;
  artwork_id: string | null;
  asset_id: string | null;
  role: string;
  strength: number;
  featured: boolean;
  title: string;
  image: string | null;
  mode: string | null;
  approval: string | null;
  locked: boolean;
  ip_basis: string | null;
  width: number | null;
  height: number | null;
  supplied?: boolean;
};
export type Collection = {
  id: string;
  name: string;
  description: string;
  kind: string;
  parent_id: string | null;
  cover_asset_id: string | null;
  artwork_ids: string[];
  member_ids: string[];
  member_roles: string[];
  member_featured: boolean[];
  member_titles: string[];
  member_images: (string | null)[];
};
export type Product = {
  kind: "showcase" | "mockup" | "production_file";
  id: string;
  name: string;
  product: string;
  color: string | null;
  artwork_ids: string[];
  image: string | null;
  created_at: string;
};
export type TrashItem = { id: string; kind: string; subject_id: string; label: string; removed_by: string; removed_at: string; artwork_id?: string };
export type Workspace = {
  id: string;
  name: string;
  status: string;
  stage: string;
  workspace_id: string | null;
  sections: Section[];
  assets: BrandAsset[];
  asset_roles: Record<string, string>;
  memory_roles: Record<string, string>;
  approval_statuses: string[];
  members: Member[];
  collections: Collection[];
  products: Product[];
  next_steps: { key: string; label: string; done: boolean }[];
  guidance: { text: string; images: { name: string; role: string; asset_id: string }[]; references: unknown[] };
  trash: TrashItem[];
};
export type BrandListItem = {
  id: string;
  name: string;
  status: string;
  stage: string;
  slogan: string;
  cover_asset_id: string | null;
  artwork_count: number;
  asset_count: number;
};
export type HistoryEntry = { id: number; at: string; actor: string; action: string; details: Record<string, unknown> };

export const APPROVAL_LABEL: Record<string, string> = {
  concept: "Concept",
  draft: "Draft",
  needs_revision: "Needs revision",
  shortlisted: "Shortlisted",
  approved: "Approved",
  official: "Official brand asset",
  production_ready: "Production ready",
  archived: "Archived",
  rejected: "Rejected",
};

export const ACTION_LABEL: Record<string, string> = {
  "brand.create": "Brand created",
  "brand.section": "Identity edited",
  "brand.section_restore": "Earlier identity version restored",
  "brand.section_lock": "Identity section locked or unlocked",
  "brand.sections_imported": "Identity imported from the incubator concept",
  "brand.status": "Brand archived or restored",
  "brand.duplicate": "Brand duplicated",
  "brand.duplicated_from": "Made as a duplicate",
  "brand.trash": "Brand moved to the trash",
  "brand.restore": "Restored from the trash",
  "brand.purge": "Permanently deleted",
  "brand.asset_add": "Brand asset added",
  "brand.asset_edit": "Brand asset edited",
  "brand.asset_version": "New asset version",
  "brand.asset_official": "Official version chosen",
  "brand.asset_trash": "Brand asset moved to the trash",
  "brand.artwork_upload": "Artwork uploaded",
  "brand.artwork_add": "Artwork added from the library",
  "brand.members_remove": "Artwork removed (in the trash)",
  "brand.members_role": "Creative memory changed",
  "brand.members_feature": "Artwork featured",
  "brand.members_unfeature": "Artwork unfeatured",
  "brand.members_move": "Artwork moved",
  "brand.members_copy": "Artwork copied",
  "brand.members_order": "Artwork reordered",
  "brand.collection_create": "Collection created",
  "brand.collection_edit": "Collection edited",
  "brand.collection_trash": "Collection moved to the trash",
  "brand.approval": "Approval status changed",
  "brand.from_project": "Made from a project",
};

export const loadBrand = (id: string) => get<Workspace>(`/brand-studio/${id}`);

export async function readFiles(files: FileList | File[]): Promise<{ filename: string; data_base64: string }[]> {
  const out = [];
  for (const f of Array.from(files)) {
    const data = await new Promise<string>((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result));
      r.onerror = () => reject(r.error ?? new Error("could not read the file"));
      r.readAsDataURL(f);
    });
    out.push({ filename: f.name, data_base64: data });
  }
  return out;
}

export function bulk(actor: string, project_id: string, member_ids: string[], action: string, extra: Record<string, unknown> = {}) {
  return send("POST", "/members/bulk", { actor, project_id, member_ids, action, ...extra });
}

export function setApproval(actor: string, kind: string, ids: string[], body: { status?: string; locked?: boolean }, brand_id?: string) {
  return send("POST", "/approvals", { actor, kind, ids, brand_id, ...body });
}
