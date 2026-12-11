-- Layered artwork editing in the Studio (ADR 0028).
--
-- A layered document is an editable composition of layers (the artwork, cut-outs of it,
-- typed text, SVG shapes, transparent images) made by hand in the browser. Every save
-- keeps the editable layers here and adds the flattened, transparent result as a new
-- accepted version (and artwork) of the design, so it can go on any product or on the
-- front or back of the showcase shirt. Earlier versions and the source stay as they are.

-- A layer edit is made by a person, not by a pass: like the source, it has no pass.
ALTER TABLE studio_version DROP CONSTRAINT studio_version_action_check;
ALTER TABLE studio_version ADD CONSTRAINT studio_version_action_check
    CHECK (action IN ('source', 'generate', 'refine', 'variation', 'area_edit', 'layer_edit'));
DO $$
DECLARE c text;
BEGIN
    FOR c IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'studio_version'::regclass AND contype = 'c'
               AND pg_get_constraintdef(oid) LIKE '%pass_id IS NULL%'
    LOOP
        EXECUTE format('ALTER TABLE studio_version DROP CONSTRAINT %I', c);
    END LOOP;
END $$;
ALTER TABLE studio_version ADD CONSTRAINT studio_version_pass_check
    CHECK ((action IN ('source', 'layer_edit')) = (pass_id IS NULL));

-- Images placed in a layered document (uploads, cut-outs, the area left behind).
ALTER TABLE asset DROP CONSTRAINT asset_kind_check;
ALTER TABLE asset ADD CONSTRAINT asset_kind_check CHECK (kind IN (
    'concept', 'mockup', 'edit', 'logo', 'pattern', 'packaging', 'apparel', 'other',
    'artwork', 'thumbnail', 'adaptation', 'production_file', 'character_sheet',
    'reference_upload', 'selection_mask', 'layer_image'));

CREATE TABLE studio_layered_doc (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id      uuid NOT NULL REFERENCES business(id),
    design_id        uuid NOT NULL REFERENCES studio_design(id),
    base_version_id  uuid NOT NULL,   -- the version the document was started from
    version_id       uuid NOT NULL,   -- the flattened result of the latest save
    name             text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
    width            integer NOT NULL CHECK (width BETWEEN 8 AND 8000),
    height           integer NOT NULL CHECK (height BETWEEN 8 AND 8000),
    document         jsonb NOT NULL CHECK (jsonb_typeof(document) = 'object'),
    layer_count      integer NOT NULL DEFAULT 0,
    saves            integer NOT NULL DEFAULT 1,
    created_by       text NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_by       text NOT NULL,
    updated_at       timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (base_version_id, design_id) REFERENCES studio_version(id, design_id),
    FOREIGN KEY (version_id, design_id) REFERENCES studio_version(id, design_id)
);
CREATE INDEX studio_layered_doc_design_idx ON studio_layered_doc (design_id, updated_at);

GRANT SELECT, INSERT, UPDATE ON studio_layered_doc TO factory_app;
ALTER TABLE studio_layered_doc ENABLE ROW LEVEL SECURITY;
CREATE POLICY studio_layered_doc_read ON studio_layered_doc FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'design_assets'));
CREATE POLICY studio_layered_doc_insert ON studio_layered_doc FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
CREATE POLICY studio_layered_doc_update ON studio_layered_doc FOR UPDATE TO factory_app
    USING (business_id = app_current_business())
    WITH CHECK (business_id = app_current_business());
