-- Studio area editing and product arrangements (ADR 0026).
--
-- Area edit: a pass that changes only a painted or lassoed part of a version. The
-- selection is stored as a mask asset; the model's image is composited onto the original
-- through that mask, so pixels outside it stay exactly as they were. The result is a
-- proposed version until a person accepts it (or discards it).
--
-- Arrangement: art and text layers placed on a product's print area by hand, saved apart
-- from the art so the same artwork can go on another product. Its print file and mockup
-- are rendered in the browser from exactly what the person saw, and stored as assets.

ALTER TABLE studio_pass DROP CONSTRAINT studio_pass_action_check;
ALTER TABLE studio_pass ADD CONSTRAINT studio_pass_action_check
    CHECK (action IN ('generate', 'refine', 'variation', 'area_edit'));
ALTER TABLE studio_pass ADD COLUMN mask_asset_id uuid REFERENCES asset(id);
ALTER TABLE studio_pass ADD CONSTRAINT studio_pass_mask_check
    CHECK ((action = 'area_edit') = (mask_asset_id IS NOT NULL));

ALTER TABLE studio_version DROP CONSTRAINT studio_version_action_check;
ALTER TABLE studio_version ADD CONSTRAINT studio_version_action_check
    CHECK (action IN ('source', 'generate', 'refine', 'variation', 'area_edit'));
-- proposed: an area edit waiting for a person; discarded: turned down (kept, hidden).
ALTER TABLE studio_version ADD COLUMN state text NOT NULL DEFAULT 'accepted'
    CHECK (state IN ('proposed', 'accepted', 'discarded'));
ALTER TABLE studio_version ADD COLUMN decided_by text;
ALTER TABLE studio_version ADD COLUMN decided_at timestamptz;

ALTER TABLE asset DROP CONSTRAINT asset_kind_check;
ALTER TABLE asset ADD CONSTRAINT asset_kind_check CHECK (kind IN (
    'concept', 'mockup', 'edit', 'logo', 'pattern', 'packaging', 'apparel', 'other',
    'artwork', 'thumbnail', 'adaptation', 'production_file', 'character_sheet',
    'reference_upload', 'selection_mask'));

CREATE TABLE studio_arrangement (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id         uuid NOT NULL REFERENCES business(id),
    design_id           uuid NOT NULL REFERENCES studio_design(id),
    product             text NOT NULL
                        CHECK (product IN ('tee_back', 'hat_front', 'tumbler_wrap')),
    name                text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
    print_area          jsonb NOT NULL,   -- {width_in, height_in}
    product_color       text NOT NULL DEFAULT '#141414'
                        CHECK (product_color ~ '^#[0-9a-fA-F]{6}$'),
    layers              jsonb NOT NULL CHECK (jsonb_typeof(layers) = 'array'),
    warnings            jsonb NOT NULL DEFAULT '[]',
    production_asset_id uuid REFERENCES asset(id),   -- print file at 300 dpi
    mockup_asset_id     uuid REFERENCES asset(id),   -- the product picture
    created_by          text NOT NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_by          text NOT NULL,
    updated_at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX studio_arrangement_design_idx ON studio_arrangement (design_id, updated_at);
ALTER TABLE product_adaptation ADD COLUMN arrangement_id uuid
    REFERENCES studio_arrangement(id);

GRANT SELECT, INSERT, UPDATE ON studio_arrangement TO factory_app;
ALTER TABLE studio_arrangement ENABLE ROW LEVEL SECURITY;
CREATE POLICY studio_arrangement_read ON studio_arrangement FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'design_assets'));
CREATE POLICY studio_arrangement_insert ON studio_arrangement FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
CREATE POLICY studio_arrangement_update ON studio_arrangement FOR UPDATE TO factory_app
    USING (business_id = app_current_business())
    WITH CHECK (business_id = app_current_business());
