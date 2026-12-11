-- Front + Back product showcase (ADR 0027).
--
-- One shirt (cut + colour) with its own front layout and back layout, each made of art
-- layers (saved artworks, used as they are) and text layers placed on that side's print
-- area. The browser renders a transparent 300 dpi print file per side and one combined
-- showcase picture (front upper left, back overlapping lower right) from exactly what
-- the person arranged; all three are stored as assets and the layers are kept so the
-- showcase can be reopened and changed.

CREATE TABLE studio_showcase (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id         uuid NOT NULL REFERENCES business(id),
    name                text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
    garment             text NOT NULL DEFAULT 'oversized_drop_shoulder_tee'
                        CHECK (garment IN ('oversized_drop_shoulder_tee')),
    color               text NOT NULL
                        CHECK (color IN ('washed_black', 'charcoal', 'gray')),
    print_look          text NOT NULL DEFAULT 'soft_wash'
                        CHECK (print_look IN ('clean', 'soft_wash')),
    front               jsonb NOT NULL,   -- {print_area: {...}, layers: [...]}
    back                jsonb NOT NULL,
    warnings            jsonb NOT NULL DEFAULT '[]',
    front_asset_id      uuid REFERENCES asset(id),   -- front print file, 300 dpi
    back_asset_id       uuid REFERENCES asset(id),   -- back print file, 300 dpi
    showcase_asset_id   uuid REFERENCES asset(id),   -- the combined picture
    created_by          text NOT NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_by          text NOT NULL,
    updated_at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX studio_showcase_business_idx ON studio_showcase (business_id, updated_at);

ALTER TABLE product_adaptation ADD COLUMN showcase_id uuid REFERENCES studio_showcase(id);
ALTER TABLE product_adaptation ADD COLUMN showcase_side text
    CHECK (showcase_side IN ('front', 'back', 'both'));

GRANT SELECT, INSERT, UPDATE ON studio_showcase TO factory_app;
ALTER TABLE studio_showcase ENABLE ROW LEVEL SECURITY;
CREATE POLICY studio_showcase_read ON studio_showcase FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'design_assets'));
CREATE POLICY studio_showcase_insert ON studio_showcase FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
CREATE POLICY studio_showcase_update ON studio_showcase FOR UPDATE TO factory_app
    USING (business_id = app_current_business())
    WITH CHECK (business_id = app_current_business());
