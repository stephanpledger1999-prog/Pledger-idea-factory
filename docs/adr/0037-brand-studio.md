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

### 8. Build from supplied designs and repeatable folder import
`POST /brand-studio/build-from-designs` finds the brand by name (never a duplicate) and files each
uploaded image with a role: logo (one at most, becomes a brand asset, never brand artwork), hero,
garment layout, pose, palette, texture or avoid, plus a short note (`collection_member.member_note`).
`brand-import FOLDER` reads a brief folder's `references.json`, checks every path stays inside the
folder, matches its sha256, decodes it with Pillow and checks type and size before writing anything,
in one transaction. Content hashes dedupe within the business, so a repeat import adds nothing and an
existing role is never overwritten. `ROLE=skip` leaves a file out entirely.

### 9. Develop a piece for the brand (Keep / Explore)
`POST /brand-studio/{id}/develop` prepares a Studio pass (next scene, change pose, try a finish,
redo, variations) on a brand design (`studio_design.brand_id`). Name, logo, palette, garment and
placement are kept by default and only change when unlocked. The prompt gets the brand rules block
and the brand's reference roles; it never asks the model for lettering, because the original
wordmark is composited later. The person reviews keep, explore, references and the exact
instruction before starting. Without an official logo the step stops (409) unless "logo" is unlocked.

Brand memory fills the Studio's reference seats (at most four) one purpose at a time: a primary
piece, then style, then composition and the rest, before any purpose gets a second seat; general
(supporting) pieces only fill what is left. A brief that names its sources ("02 and 03 in 01's
stone") passes `references`: those brand pieces are attached as "chosen for this piece", sent
first, and brand memory fills only the remaining seats without repeating them (`[]` clears the
picks). Added after the first Shredded Empire run, where two primary pieces and two logo concepts
took every seat and the named stone texture (01) never reached the model.

### 10. Rewrite one section with AI
Job kind `brand_section` writes a new section version as a draft that is not current; a locked
section refuses. A person makes it current.

### 11. Print layouts keep the original mark as its own layer
`POST /brand-studio/{id}/layout` builds a front (art on top, official logo centred below, never
enlarged) or back (emblem alone) print, saved as a layered Studio document with the mark as a locked
layer from the official file. Checks report the source sha256, that the mark's opaque pixels are
identical after composing, size, ppi at 12 in, and the share of semi-transparent pixels. Nothing is
marked print-ready; a person approves.

## Consequences
- Migration 0030 adds the tables and columns above and extends `collection.status` with `trashed` and `reference_role` with `typography`. Existing brands, projects and artwork are untouched until opened.
- Brand ids, concept versions and incubator jobs are unchanged, so the incubator keeps working beside the studio.
- Not yet in this step: generation that uses the brand brief and assets (next scene, redo with keep/change, section regeneration, consistency check, product logo choice), layer-level selective editing and the Shredded Empire build. They come in later changes under this ADR.

### Follow-up (2026-12-15): transparent results and jobs that outlive the app
- Brand passes on a cut-out piece ask for a transparent result (`background: transparent`,
  knocked out locally after the image model paints its solid background).
- A front print layout cuts out art that is fully opaque (`remove_background`, default on):
  the cut-out is stored as its own layer image; the artwork itself is never changed, and a
  cut that would remove the art (a plain image) is skipped. The colour-version kind `cutout`
  (full colour, background removed) does the same for an existing artwork.
- Closing the app stops its jobs: a clean stop cancels them in the app's shutdown, and each
  worker watches the app's process (pid and start time) and stops itself and its provider
  processes when the app is gone (`ops/parent_watch.py`), so a killed app no longer leaves a
  job spending plan limits. The next start still settles the interrupted run.
