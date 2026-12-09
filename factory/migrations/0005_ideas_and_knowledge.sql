-- 0005: idea records with versions and provenance claims, and the knowledge layer
-- (facets, themes with change history, relationship edges, embeddings).
-- Architecture review "Database and knowledge architecture"; acceptance V-01 to V-05.
--
-- Every table carries business_id. Child rows reference (idea_id, business_id) together,
-- so a child can never point at another business's idea.

CREATE EXTENSION IF NOT EXISTS vector;

INSERT INTO data_category (name, description) VALUES
    ('ideas', 'Idea records, versions, claims, facets, themes and relationships');

CREATE TYPE provenance_class AS ENUM ('verified', 'sourced', 'estimate', 'assumption', 'speculation');
CREATE TYPE pipeline_layer AS ENUM ('raw', 'qualified', 'developed', 'human_review', 'production');
CREATE TYPE exploration_lane AS ENUM ('established', 'adjacent', 'experimental');

-- Append-only guard shared by versions, claims and history tables.
CREATE FUNCTION forbid_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'check_violation';
END $$;

-- Stable core row. Content lives in idea_version; the current layer is also kept as an event log.
CREATE TABLE idea (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id     uuid NOT NULL REFERENCES business(id),
    brand_id        uuid REFERENCES brand(id),
    environment     environment_name NOT NULL,
    lane            exploration_lane NOT NULL,
    layer           pipeline_layer NOT NULL DEFAULT 'raw',
    status          text NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'duplicate', 'archived')),
    duplicate_of    uuid REFERENCES idea(id),
    current_version integer NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, business_id),
    CHECK ((status = 'duplicate') = (duplicate_of IS NOT NULL)),
    CHECK (duplicate_of IS DISTINCT FROM id)
);
CREATE INDEX idea_business_layer_idx ON idea (business_id, layer, status);

CREATE TABLE idea_version (
    idea_id          uuid NOT NULL,
    business_id      uuid NOT NULL,
    version          integer NOT NULL CHECK (version >= 1),
    title            text NOT NULL CHECK (length(btrim(title)) > 0),
    summary          text NOT NULL CHECK (length(btrim(summary)) > 0),
    body             jsonb NOT NULL,
    content_hash     text NOT NULL,
    operation_id     uuid REFERENCES external_operation(id),
    model            text,
    prompt_version   text,
    created_by       text NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    search_document  tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', title), 'A')
        || setweight(to_tsvector('english', summary), 'B')
    ) STORED,
    PRIMARY KEY (idea_id, version),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id)
);
CREATE INDEX idea_version_search_idx ON idea_version USING gin (search_document);
CREATE INDEX idea_version_hash_idx ON idea_version (business_id, content_hash);
CREATE TRIGGER idea_version_append_only BEFORE UPDATE OR DELETE ON idea_version
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

-- Every substantive statement is a claim with a provenance class.
CREATE TABLE claim (
    id             bigserial PRIMARY KEY,
    idea_id        uuid NOT NULL,
    business_id    uuid NOT NULL,
    version        integer NOT NULL,
    field          text NOT NULL CHECK (length(btrim(field)) > 0),
    statement      text NOT NULL CHECK (length(btrim(statement)) > 0),
    value          jsonb,
    provenance     provenance_class NOT NULL,
    confidence     numeric(4, 3) CHECK (confidence BETWEEN 0 AND 1),
    sources        jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(sources) = 'array'),
    inputs         jsonb,
    verified_by    text,
    verified_at    timestamptz,
    model          text,
    prompt_version text,
    expires_at     timestamptz,
    created_at     timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (idea_id, version) REFERENCES idea_version(idea_id, version),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id),
    -- A sourced claim needs a stored link; a verified claim needs who and when;
    -- an estimate shows its inputs. Assumptions and speculation need none of these,
    -- and are never presented as facts.
    CHECK (provenance <> 'sourced' OR jsonb_array_length(sources) > 0),
    CHECK (provenance <> 'verified' OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)),
    CHECK (provenance <> 'estimate' OR inputs IS NOT NULL),
    -- Only a person can verify; a model may never produce a verified claim.
    CHECK (provenance <> 'verified' OR model IS NULL)
);
CREATE INDEX claim_idea_idx ON claim (idea_id, version);
CREATE TRIGGER claim_append_only BEFORE UPDATE OR DELETE ON claim
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

CREATE TABLE idea_layer_event (
    id          bigserial PRIMARY KEY,
    idea_id     uuid NOT NULL,
    business_id uuid NOT NULL,
    from_layer  pipeline_layer,
    to_layer    pipeline_layer NOT NULL,
    reason      text NOT NULL,
    actor       text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id)
);
CREATE TRIGGER idea_layer_event_append_only BEFORE UPDATE OR DELETE ON idea_layer_event
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

-- Human ratings are feedback, never evidence of demand.
CREATE TABLE idea_feedback (
    id          bigserial PRIMARY KEY,
    idea_id     uuid NOT NULL,
    business_id uuid NOT NULL,
    rating      smallint CHECK (rating BETWEEN 1 AND 5),
    note        text,
    actor       text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id),
    CHECK (rating IS NOT NULL OR note IS NOT NULL)
);

-- Outputs that failed validation are kept for diagnosis, never stored as ideas (V-01).
CREATE TABLE generation_failure (
    id           bigserial PRIMARY KEY,
    business_id  uuid NOT NULL REFERENCES business(id),
    environment  environment_name NOT NULL,
    workflow     text NOT NULL,
    operation_id uuid REFERENCES external_operation(id),
    attempt      integer NOT NULL,
    raw_output   text,
    errors       jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- Facets: fixed dimensions with controlled values.
CREATE TABLE facet (
    name        text PRIMARY KEY,
    description text NOT NULL,
    multi_value boolean NOT NULL DEFAULT true
);
CREATE TABLE facet_value (
    facet       text NOT NULL REFERENCES facet(name),
    value       text NOT NULL,
    description text,
    PRIMARY KEY (facet, value)
);
CREATE TABLE idea_facet (
    idea_id     uuid NOT NULL,
    business_id uuid NOT NULL,
    facet       text NOT NULL,
    value       text NOT NULL,
    confidence  numeric(4, 3) CHECK (confidence BETWEEN 0 AND 1),
    assigned_by text NOT NULL,
    assigned_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (idea_id, facet, value),
    FOREIGN KEY (facet, value) REFERENCES facet_value(facet, value),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id)
);

-- Emergent themes. Membership keeps its history so the taxonomy at any past time
-- can be rebuilt from theme_change plus theme_membership (V-03).
CREATE TABLE theme (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id  uuid NOT NULL REFERENCES business(id),
    name         text NOT NULL CHECK (length(btrim(name)) > 0),
    description  text NOT NULL DEFAULT '',
    status       text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'merged', 'retired')),
    merged_into  uuid REFERENCES theme(id),
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, business_id),
    CHECK ((status = 'merged') = (merged_into IS NOT NULL))
);
CREATE UNIQUE INDEX theme_active_name_idx ON theme (business_id, lower(name)) WHERE status = 'active';

CREATE TABLE theme_alias (
    theme_id    uuid NOT NULL REFERENCES theme(id),
    alias       text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (theme_id, alias)
);

CREATE TABLE theme_membership (
    id          bigserial PRIMARY KEY,
    idea_id     uuid NOT NULL,
    theme_id    uuid NOT NULL,
    business_id uuid NOT NULL,
    score       numeric(5, 4),
    assigned_by text NOT NULL,
    assigned_at timestamptz NOT NULL DEFAULT now(),
    removed_at  timestamptz,
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id),
    FOREIGN KEY (theme_id, business_id) REFERENCES theme(id, business_id),
    CHECK (removed_at IS NULL OR removed_at >= assigned_at)
);
CREATE UNIQUE INDEX theme_membership_open_idx ON theme_membership (idea_id, theme_id)
    WHERE removed_at IS NULL;

CREATE TABLE theme_change (
    id          bigserial PRIMARY KEY,
    business_id uuid NOT NULL REFERENCES business(id),
    theme_id    uuid NOT NULL REFERENCES theme(id),
    kind        text NOT NULL CHECK (kind IN ('create', 'rename', 'merge', 'retire', 'undo')),
    before      jsonb,
    after       jsonb,
    undoes      bigint REFERENCES theme_change(id),
    actor       text NOT NULL,
    reason      text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK ((kind = 'undo') = (undoes IS NOT NULL))
);
CREATE TRIGGER theme_change_append_only BEFORE UPDATE OR DELETE ON theme_change
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

CREATE TABLE idea_edge (
    source_id   uuid NOT NULL,
    target_id   uuid NOT NULL,
    business_id uuid NOT NULL,
    kind        text NOT NULL
                CHECK (kind IN ('duplicate_of', 'variant_of', 'similar_to', 'complements',
                                'derived_from', 'contradicts')),
    score       numeric(5, 4),
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source_id, target_id, kind),
    FOREIGN KEY (source_id, business_id) REFERENCES idea(id, business_id),
    FOREIGN KEY (target_id, business_id) REFERENCES idea(id, business_id),
    CHECK (source_id <> target_id)
);
CREATE INDEX idea_edge_target_idx ON idea_edge (target_id);

-- Embeddings record the model that produced them; vectors from different models are never compared.
-- Dimension is per model, so the column is unconstrained; approximate indexes are created
-- per model as partial expression indexes once a model is chosen (V-06).
CREATE TABLE embedding (
    idea_id     uuid NOT NULL,
    business_id uuid NOT NULL,
    version     integer NOT NULL,
    model       text NOT NULL,
    dims        integer NOT NULL CHECK (dims > 0),
    vec         vector NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (idea_id, version, model),
    FOREIGN KEY (idea_id, version) REFERENCES idea_version(idea_id, version),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id),
    CHECK (vector_dims(vec) = dims)
);
CREATE INDEX embedding_model_idx ON embedding (business_id, model);

-- Row-level security: read through ownership or an 'ideas' sharing grant, write only as owner.
GRANT SELECT, INSERT, UPDATE, DELETE ON
    idea, idea_version, claim, idea_layer_event, idea_feedback, generation_failure,
    idea_facet, theme, theme_alias, theme_membership, theme_change, idea_edge, embedding
    TO factory_app;
GRANT SELECT ON facet, facet_value TO factory_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO factory_app;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['idea', 'idea_version', 'claim', 'idea_layer_event', 'idea_feedback',
                             'generation_failure', 'idea_facet', 'theme', 'theme_membership',
                             'theme_change', 'idea_edge', 'embedding']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR SELECT TO factory_app '
                       'USING (app_can_read(business_id, ''ideas''))', t || '_read', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR INSERT TO factory_app '
                       'WITH CHECK (business_id = app_current_business())', t || '_insert', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR UPDATE TO factory_app '
                       'USING (business_id = app_current_business()) '
                       'WITH CHECK (business_id = app_current_business())', t || '_update', t);
    END LOOP;
END $$;

ALTER TABLE theme_alias ENABLE ROW LEVEL SECURITY;
CREATE POLICY theme_alias_read ON theme_alias FOR SELECT TO factory_app
    USING (EXISTS (SELECT 1 FROM theme th WHERE th.id = theme_id));
CREATE POLICY theme_alias_insert ON theme_alias FOR INSERT TO factory_app
    WITH CHECK (EXISTS (SELECT 1 FROM theme th WHERE th.id = theme_id
                        AND th.business_id = app_current_business()));
CREATE POLICY theme_alias_delete ON theme_alias FOR DELETE TO factory_app
    USING (EXISTS (SELECT 1 FROM theme th WHERE th.id = theme_id
                   AND th.business_id = app_current_business()));

-- History is kept by the triggers above; the application role may not delete it.
REVOKE DELETE ON idea_version, claim, idea_layer_event, theme_change FROM factory_app;

-- Starting facets (configurable; values can be added without a migration).
INSERT INTO facet (name, description, multi_value) VALUES
    ('product_type', 'What kind of object or offering it is', true),
    ('occasion', 'Event or moment it serves', true),
    ('audience', 'Who it is for', true),
    ('medium', 'Process or medium needed to make it', true),
    ('price_band', 'Expected retail price band', false);
INSERT INTO facet_value (facet, value) VALUES
    ('product_type', 'drinkware'), ('product_type', 'signage'), ('product_type', 'apparel'),
    ('product_type', 'home_decor'), ('product_type', 'jewelry_accessory'),
    ('product_type', 'stationery_print'), ('product_type', 'keepsake'), ('product_type', 'gift_set'),
    ('product_type', 'digital_product'), ('product_type', 'service'), ('product_type', 'other'),
    ('occasion', 'wedding'), ('occasion', 'anniversary'), ('occasion', 'birthday'),
    ('occasion', 'memorial'), ('occasion', 'holiday'), ('occasion', 'religious_milestone'),
    ('occasion', 'corporate'), ('occasion', 'everyday'), ('occasion', 'other'),
    ('audience', 'individuals'), ('audience', 'couples'), ('audience', 'families'),
    ('audience', 'churches'), ('audience', 'businesses'), ('audience', 'schools_teams'),
    ('audience', 'other'),
    ('medium', 'laser_engraving'), ('medium', 'laser_cutting'), ('medium', 'uv_printing'),
    ('medium', 'sublimation'), ('medium', 'vinyl'), ('medium', 'embroidery'),
    ('medium', 'screen_printing'), ('medium', '3d_printing'), ('medium', 'woodworking'),
    ('medium', 'digital_only'), ('medium', 'other'),
    ('price_band', 'under_25'), ('price_band', '25_to_75'), ('price_band', '75_to_200'),
    ('price_band', 'over_200');
