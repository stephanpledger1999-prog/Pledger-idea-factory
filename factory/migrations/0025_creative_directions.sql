-- Saved creative directions, independent slogans and quick feedback (ADR 0031).
--
-- creative_direction: a reusable brief a person saves once and starts from in one click:
--   preferred artwork styles, slogan tone, garments, placement, references, things to
--   avoid and an equipment preset. Generating from it writes a short, editable summary
--   that becomes the run's direction; the run records which direction it came from.
-- collection.creative_direction_id: the direction a project works in (kept when the
--   project is reopened).
-- design_slogan: slogans for one artwork, kept apart from the picture so the artwork and
--   the wording can be refined independently. A slogan comes from the concept that made
--   the artwork, from a slogan-writing call, or from a person. One slogan per artwork may
--   be chosen for a project (or for no project).
-- studio_showcase.project_id: the project a front + back try-on was made for.
-- creative_feedback gains quick tags (Favorite, Would wear this, Too generic, ...) and a
--   scope: this design only, this project, or future batches. Only 'future' feedback
--   steers a person's Creative DNA; 'project' steers that project's; 'design' is used only
--   when refining that one design.

CREATE TABLE creative_direction (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id         uuid NOT NULL REFERENCES business(id),
    name                text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 80),
    art_styles          jsonb NOT NULL DEFAULT '[]',   -- ["original anime-inspired illustration"]
    slogan_tone         text NOT NULL DEFAULT '' CHECK (length(slogan_tone) <= 300),
    garments            jsonb NOT NULL DEFAULT '[]',   -- ["oversized_tee", "hoodie"]
    placement           text NOT NULL DEFAULT 'front_emblem_back_print'
                        CHECK (placement IN ('front_emblem_back_print', 'front_only',
                                             'back_only', 'full_front', 'artwork_only')),
    lettering           text NOT NULL DEFAULT 'separate'
                        CHECK (lettering IN ('separate', 'in_art', 'none')),
    palette             jsonb NOT NULL DEFAULT '[]',
    reference_artwork_ids jsonb NOT NULL DEFAULT '[]',
    reference_notes     text NOT NULL DEFAULT '' CHECK (length(reference_notes) <= 600),
    avoid               jsonb NOT NULL DEFAULT '[]',   -- plain words to stay away from
    avoid_areas         jsonb NOT NULL DEFAULT '[]',   -- creative-area slugs excluded
    include_areas       jsonb NOT NULL DEFAULT '[]',   -- creative-area slugs focused on
    equipment_preset_id uuid REFERENCES equipment_preset(id) ON DELETE SET NULL,
    notes               text NOT NULL DEFAULT '' CHECK (length(notes) <= 600),
    variety             text NOT NULL DEFAULT 'balanced'
                        CHECK (variety IN ('close', 'balanced', 'explore')),
    quantity            integer NOT NULL DEFAULT 4 CHECK (quantity BETWEEN 1 AND 12),
    status              text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    created_by          text NOT NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_by          text NOT NULL,
    updated_at          timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX creative_direction_name_uniq ON creative_direction (business_id, lower(name))
    WHERE status = 'active';

ALTER TABLE collection ADD COLUMN creative_direction_id uuid REFERENCES creative_direction(id);
ALTER TABLE studio_showcase ADD COLUMN project_id uuid REFERENCES collection(id);
CREATE INDEX studio_showcase_project_idx ON studio_showcase (project_id);

CREATE TABLE design_slogan (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id  uuid NOT NULL REFERENCES business(id),
    artwork_id   uuid NOT NULL REFERENCES artwork(id),
    text         text NOT NULL CHECK (length(btrim(text)) BETWEEN 1 AND 80),
    why          text NOT NULL DEFAULT '' CHECK (length(why) <= 300),
    source       text NOT NULL CHECK (source IN ('concept', 'written', 'person')),
    direction_id uuid REFERENCES creative_direction(id),
    project_id   uuid REFERENCES collection(id),
    operation_id uuid REFERENCES external_operation(id),
    created_by   text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX design_slogan_artwork_idx ON design_slogan (artwork_id, created_at);
CREATE UNIQUE INDEX design_slogan_text_uniq ON design_slogan (artwork_id, lower(btrim(text)));

-- The slogan chosen for an artwork, once per project (and once with no project), so the
-- same line can be chosen in two projects without one choice erasing the other.
CREATE TABLE design_slogan_choice (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    business_id uuid NOT NULL REFERENCES business(id),
    artwork_id  uuid NOT NULL REFERENCES artwork(id),
    slogan_id   uuid NOT NULL REFERENCES design_slogan(id),
    project_id  uuid REFERENCES collection(id),
    chosen_by   text NOT NULL,
    chosen_at   timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX design_slogan_choice_uniq ON design_slogan_choice
    (artwork_id, coalesce(project_id, '00000000-0000-0000-0000-000000000000'::uuid));
CREATE INDEX design_slogan_choice_project_idx ON design_slogan_choice (project_id, chosen_at DESC);

ALTER TABLE creative_feedback
    ADD COLUMN tag text CHECK (tag IN ('favorite', 'would_wear', 'too_generic', 'too_cluttered',
                                       'wrong_style', 'weak_slogan')),
    ADD COLUMN scope text NOT NULL DEFAULT 'future'
        CHECK (scope IN ('design', 'project', 'future'));
ALTER TABLE creative_feedback ADD CONSTRAINT creative_feedback_project_scope
    CHECK (scope <> 'project' OR project_id IS NOT NULL);

GRANT SELECT, INSERT, UPDATE ON creative_direction, design_slogan, design_slogan_choice
    TO factory_app;
GRANT UPDATE (creative_direction_id) ON collection TO factory_app;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['creative_direction', 'design_slogan', 'design_slogan_choice']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR SELECT TO factory_app '
                       'USING (app_can_read(business_id, %L))', t || '_read', t, 'design_assets');
        EXECUTE format('CREATE POLICY %I ON %I FOR INSERT TO factory_app '
                       'WITH CHECK (business_id = app_current_business())', t || '_insert', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR UPDATE TO factory_app '
                       'USING (business_id = app_current_business()) '
                       'WITH CHECK (business_id = app_current_business())', t || '_update', t);
    END LOOP;
END $$;
