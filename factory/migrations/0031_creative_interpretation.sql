-- Creative interpretation (ADR 0039).
--
-- creative_board: a set of concepts shown to a person before anything is drawn (Deep
--   exploration's twelve candidates, the strongest six shown). The person chooses, rejects,
--   combines, refines or explores further; chosen concepts are drawn by a later run that
--   carries the board's settings (`request`, `config`).
-- creative_concept gains its place on a board: state, rank and where it came from (written
--   by the board's run, combined from others, explored from one, or refined from one with
--   the person's words).
-- creative_preference: what a person's feedback taught for later work, kept apart from the
--   one-off revision it came with. Scoped to a brand, a project, a saved direction, an
--   audience or everything; removable at any time.
-- brand_creative_world: a brand's own creative world (audience psychology, source material,
--   subject treatment, favoured lenses). Read only for that brand's work.

CREATE TABLE creative_board (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id  uuid NOT NULL REFERENCES business(id),
    run_id       uuid REFERENCES generation_run(id),
    brand_id     uuid REFERENCES brand(id),
    project_id   uuid REFERENCES collection(id),
    direction_id uuid REFERENCES creative_direction(id) ON DELETE SET NULL,
    title        text NOT NULL DEFAULT '' CHECK (length(title) <= 200),
    status       text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'archived')),
    request      jsonb NOT NULL,          -- the art request the board was written for
    config       jsonb NOT NULL,          -- the run's GenerationConfig, reused to draw
    study        jsonb NOT NULL DEFAULT '{}',
    created_by   text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX creative_board_business_idx ON creative_board (business_id, created_at DESC);

ALTER TABLE creative_concept
    ADD COLUMN board_id    uuid REFERENCES creative_board(id),
    ADD COLUMN board_state text CHECK (board_state IN ('shown', 'more', 'chosen', 'rejected')),
    ADD COLUMN board_rank  integer,
    ADD COLUMN origin      jsonb NOT NULL DEFAULT '{}';
CREATE INDEX creative_concept_board_idx ON creative_concept (board_id) WHERE board_id IS NOT NULL;

CREATE TABLE creative_preference (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id  uuid NOT NULL REFERENCES business(id),
    scope        text NOT NULL CHECK (scope IN ('brand', 'project', 'direction', 'audience',
                                                'everything')),
    brand_id     uuid REFERENCES brand(id),
    project_id   uuid REFERENCES collection(id),
    direction_id uuid REFERENCES creative_direction(id) ON DELETE CASCADE,
    audience     text CHECK (audience ~ '^[a-z0-9_]{1,40}$'),
    statement    text NOT NULL CHECK (length(statement) BETWEEN 3 AND 300),
    source_text  text NOT NULL DEFAULT '' CHECK (length(source_text) <= 600),
    concept_id   uuid REFERENCES creative_concept(id),
    actor        text NOT NULL,
    active       boolean NOT NULL DEFAULT true,
    created_at   timestamptz NOT NULL DEFAULT now(),
    retired_by   text,
    retired_at   timestamptz,
    CHECK (scope <> 'brand' OR brand_id IS NOT NULL),
    CHECK (scope <> 'project' OR project_id IS NOT NULL),
    CHECK (scope <> 'direction' OR direction_id IS NOT NULL),
    CHECK (scope <> 'audience' OR audience IS NOT NULL)
);
CREATE INDEX creative_preference_active_idx ON creative_preference (business_id, created_at DESC)
    WHERE active;

CREATE TABLE brand_creative_world (
    business_id  uuid NOT NULL REFERENCES business(id),
    brand_id     uuid NOT NULL REFERENCES brand(id),
    profile      jsonb NOT NULL,
    version      text NOT NULL,
    updated_by   text NOT NULL,
    updated_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, brand_id)
);

GRANT SELECT, INSERT, UPDATE ON creative_board, creative_preference, brand_creative_world
    TO factory_app;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['creative_board', 'creative_preference', 'brand_creative_world']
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
