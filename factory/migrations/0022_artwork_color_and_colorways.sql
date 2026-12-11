-- Artwork Color and colorways (ADR 0029).
--
-- Artwork Color (Original, Grayscale, Black Ink, White Ink) is applied in the browser to
-- everything on a showcase side or a product layout; the preview and the print file are
-- drawn from the same recoloured pixels and the server checks the print file matches.
-- A showcase keeps each side's choice in its front/back jsonb ("ink"); a product layout
-- keeps one for the whole layout. A colorway is a reusable named set of shirt colour,
-- print look and each side's Artwork Color.

ALTER TABLE studio_arrangement ADD COLUMN art_color text NOT NULL DEFAULT 'original'
    CHECK (art_color IN ('original', 'grayscale', 'black_ink', 'white_ink'));
-- Black/White Ink on shaded art: put the ink on the other tone (light <-> dark parts).
ALTER TABLE studio_arrangement ADD COLUMN art_color_swap boolean NOT NULL DEFAULT false;

CREATE TABLE studio_colorway (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    name        text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
    color       text NOT NULL CHECK (color IN ('washed_black', 'charcoal', 'gray')),
    print_look  text NOT NULL DEFAULT 'soft_wash' CHECK (print_look IN ('clean', 'soft_wash')),
    front_ink   text NOT NULL DEFAULT 'original'
                CHECK (front_ink IN ('original', 'grayscale', 'black_ink', 'white_ink')),
    back_ink    text NOT NULL DEFAULT 'original'
                CHECK (back_ink IN ('original', 'grayscale', 'black_ink', 'white_ink')),
    front_ink_swap boolean NOT NULL DEFAULT false,
    back_ink_swap  boolean NOT NULL DEFAULT false,
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX studio_colorway_name_idx ON studio_colorway (business_id, lower(name));

GRANT SELECT, INSERT, UPDATE ON studio_colorway TO factory_app;
ALTER TABLE studio_colorway ENABLE ROW LEVEL SECURITY;
CREATE POLICY studio_colorway_read ON studio_colorway FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'design_assets'));
CREATE POLICY studio_colorway_insert ON studio_colorway FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
CREATE POLICY studio_colorway_update ON studio_colorway FOR UPDATE TO factory_app
    USING (business_id = app_current_business())
    WITH CHECK (business_id = app_current_business());
