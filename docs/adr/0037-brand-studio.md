# ADR 0037: Brand Studio (brand workspace, identity versions, brand assets, approvals, trash)

- Status: Accepted (Stephan's "Brand Studio" request and its additional requirements, 2026-12-14 15:33 and 15:44 UTC). Step 1 of several: brand-aware generation, layered selective editing and the Shredded Empire build follow in later changes on the same ADR
- Date: 2026-12-14
- Extends: ADR 0014 (Brand Incubator), ADR 0025/0026 (Studio, area edit), ADR 0027 (front + back showcase), ADR 0028 (layered editor), ADR 0035 (Artwork DNA, brand DNA)

## Context
Brands existed only as incubator records: an append-only concept JSON written by the incubator, a lifecycle stage and source links. A person could not edit a brand's story, lock what they approved, keep several versions of a logo and choose the official one, manage which artwork belongs to a brand, or undo a removal. Stephan asked for one permanent, reusable place for every brand that works for a beginner, with nothing ever lost by accident and AI never overwriting what he approved. Shredded Empire, which already exists in the incubator, is the first real case.

## Decision

### 1. One brand, one workspace project
A brand's artwork is the membership of its **workspace**: a `collection` of kind `project`, linked by `brand_id`, with no parent. Artwork is never copied: the same piece can be in any number of brands, projects and collections. The workspace is created on first open and gathers the artwork already tied to the brand (`artwork.brand_id`, `brand_source`), except pieces that are brand assets (logos stay under Logos & Assets) and pieces whose removal is in the trash. A brand's collections are further `collection` rows with the same `brand_id`, nested through `parent_collection_id`.

Creative memory is the existing `collection_member.reference_role` (primary inspiration, composition, style, palette, character, typography (new), supporting, exclude), so the generation pipeline that already reads project references reads brand memory the same way. `collection_member.featured` is new.

### 2. Identity sections are versioned and lockable (`brand_section`, `brand_section_version`)
Seventeen sections (name, slogan, philosophy, story, audience, customer, voice, themes, direction, palette, typography, signature elements, rules, products, packaging, marketing, future) each keep append-only versions with their source (person, ai, imported, restored) and a current pointer. A locked section refuses AI writes and still accepts a person's. Never-written sections are seeded once from the latest incubator concept (source `imported`), so incubator work is kept, not repeated. Renaming happens through the name section and refuses a name another live brand has.

### 3. Brand assets have versions and an official version only a person chooses
`brand_asset` (role: primary/secondary logo, wordmark, emblem, monogram, sleeve graphic, neck label, pattern, typography, palette, packaging, hero artwork, reference, other) with append-only `brand_asset_version` rows pointing at an artwork, a stored file or data. The first version becomes official; later versions do not until a person picks one. Generated versions are never made official automatically, and a locked asset refuses generated versions. Uploaded logos are stored as artwork so they can go on products; references are stored as plain files.

### 4. Approval status and locks for anything (`approval_state`, `approval_event`)
Concept, draft, needs revision, shortlisted, approved, official brand asset, production ready, archived, rejected, plus a lock, for artwork, brand assets, studio designs, layouts and showcases. `ensure_ai_may_change()` is the single check later AI steps call before changing a subject.

### 5. Removal goes to a trash that can be undone (`trash_item`)
Removing artwork from a brand or collection, trashing a collection, an asset or a whole brand writes a trash row with what is needed to restore it (a removed member's row is restored with `jsonb_populate_record`). Permanent deletion needs the word DELETE typed, marks a brand `deleted` and never deletes library artwork or files.

### 6. History
Every change is audited with the brand id in its details, and the History tab reads the audit log.

### 7. Screens
`/brand-studio`: brand list (active, archived, all), create by hand (an existing brand with the same name is offered first), and the trash. `/brand-studio?id=` opens the workspace with tabs Overview, Identity, Logos & Assets, Artwork, Collections, Products, Mockups, References, History and Settings. The artwork grid has large thumbnails, select all and bulk actions, a context menu, drag to reorder and drag onto collections. Settings shows the exact brief the AI will receive (`brand_guidance`), archive, duplicate and trash. "Brands" is a new top-level sidebar place; the incubator's `/brands` stays under Library.

## Consequences
- Migration 0030 adds the tables and columns above and extends `collection.status` with `trashed` and `reference_role` with `typography`. Existing brands, projects and artwork are untouched until opened.
- Brand ids, concept versions and incubator jobs are unchanged, so the incubator keeps working beside the studio.
- Not yet in this step: generation that uses the brand brief and assets (next scene, redo with keep/change, section regeneration, consistency check, product logo choice), layer-level selective editing and the Shredded Empire build. They come in later changes under this ADR.
