-- 0008: structural labels for ideas, and the creative entities of the expansion
-- (ADR 0018): artwork as its own entity, original universes and characters,
-- collections, product adaptations and creative modes. Wider product facets.

-- Wider facet vocabulary: apparel, headwear, art and more. Values stay configurable.
INSERT INTO facet (name, description, multi_value) VALUES
    ('strategy', 'Generation strategy that produced the idea', false);
INSERT INTO facet_value (facet, value) VALUES
    ('product_type', 'wall_art'), ('product_type', 'fine_art_print'),
    ('product_type', 'headwear'), ('product_type', 'apparel_top'),
    ('product_type', 'apparel_bottom'), ('product_type', 'outerwear'),
    ('product_type', 'activewear'), ('product_type', 'original_garment'),
    ('product_type', 'bags'), ('product_type', 'socks_footwear'),
    ('product_type', 'sticker_decal'), ('product_type', 'phone_tech_accessory'),
    ('product_type', 'furniture'), ('product_type', 'lighting'),
    ('product_type', 'toys_games'), ('product_type', 'tools_gear'),
    ('product_type', 'packaging'), ('product_type', 'collection'),
    ('product_type', 'brand_concept'), ('product_type', 'artwork'),
    ('occasion', 'none'),
    ('audience', 'collectors'), ('audience', 'fans'), ('audience', 'athletes'),
    ('audience', 'creators'), ('audience', 'general_public'),
    ('medium', 'dtf_transfer'), ('medium', 'heat_transfer'), ('medium', 'patches'),
    ('medium', 'cut_and_sew'), ('medium', 'knitting'), ('medium', 'leatherwork'),
    ('medium', 'metal_fabrication'), ('medium', 'cnc'), ('medium', 'resin_casting'),
    ('medium', 'ceramics'), ('medium', 'glass'), ('medium', 'textile_printing'),
    ('medium', 'outsourced'),
    ('strategy', 'gift_product'), ('strategy', 'artistic_composition'),
    ('strategy', 'signature_product'), ('strategy', 'premium_luxury'),
    ('strategy', 'apparel_graphic'), ('strategy', 'garment_design'),
    ('strategy', 'headwear_design'), ('strategy', 'collection'),
    ('strategy', 'innovative_product'), ('strategy', 'brand_concept'),
    ('strategy', 'unconventional_manufacturing'), ('strategy', 'new_opportunity');

-- Structure of an idea, labelled by a separate pass (not by the generator), so that
-- repetition of the same pattern is visible even when the wording differs.
CREATE TABLE idea_structure (
    idea_id        uuid PRIMARY KEY,
    business_id    uuid NOT NULL,
    archetype      text NOT NULL,
    personalization text NOT NULL,
    object_count   text NOT NULL CHECK (object_count IN ('one', 'two', 'three_plus', 'none')),
    audience_specificity text NOT NULL CHECK (audience_specificity IN ('broad', 'segment', 'niche')),
    value_driver   text NOT NULL,
    novelty_axis   text NOT NULL,
    signature      text NOT NULL,   -- archetype|personalization|object_count|audience|value|product_type
    labelled_by    text NOT NULL,
    prompt_version text NOT NULL,
    operation_id   uuid REFERENCES external_operation(id),
    labelled_at    timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id)
);
CREATE INDEX idea_structure_sig_idx ON idea_structure (business_id, signature);

-- Asset kinds for the expansion.
ALTER TABLE asset DROP CONSTRAINT asset_kind_check;
ALTER TABLE asset ADD CONSTRAINT asset_kind_check CHECK (kind IN (
    'concept', 'mockup', 'edit', 'logo', 'pattern', 'packaging', 'apparel', 'other',
    'artwork', 'thumbnail', 'adaptation', 'production_file', 'character_sheet',
    'reference_upload'));

-- Original universes and characters: persistent, so later artwork stays consistent.
CREATE TABLE universe (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id  uuid NOT NULL REFERENCES business(id),
    name         text NOT NULL,
    logline      text NOT NULL,
    spec         jsonb NOT NULL DEFAULT '{}',  -- setting, factions, mythology, tone, visual rules
    status       text NOT NULL DEFAULT 'exploring'
                 CHECK (status IN ('exploring', 'developing', 'established', 'dormant')),
    created_by   text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_id, name)
);
CREATE TABLE character (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id   uuid NOT NULL REFERENCES business(id),
    universe_id   uuid REFERENCES universe(id),
    name          text NOT NULL,
    spec          jsonb NOT NULL DEFAULT '{}', -- appearance, outfit, palette, personality, story
    reference_asset_id uuid REFERENCES asset(id),
    created_by    text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_id, universe_id, name)
);

-- Artwork: an independent entity. Needs no idea, product, brand or collection.
CREATE TABLE artwork (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id     uuid NOT NULL REFERENCES business(id),
    title           text NOT NULL,
    description     text NOT NULL,
    mode            text NOT NULL,            -- creative mode that produced it
    style           text NOT NULL,
    subject         text NOT NULL,
    mood            text,
    palette         jsonb NOT NULL DEFAULT '[]',   -- measured hex colors with shares
    master_asset_id uuid NOT NULL REFERENCES asset(id),
    thumbnail_asset_id uuid REFERENCES asset(id),
    width           integer,
    height          integer,
    aspect_ratio    text,
    prompt          text NOT NULL,
    brief           jsonb NOT NULL,           -- the full structured brief
    provider        text NOT NULL,
    model           text,
    parameters      jsonb NOT NULL DEFAULT '{}',
    product_applications jsonb NOT NULL DEFAULT '[]',
    parent_artwork_id uuid REFERENCES artwork(id),
    relation_to_parent text CHECK (relation_to_parent IN ('revision', 'variation', 'combination')),
    universe_id     uuid REFERENCES universe(id),
    brand_id        uuid REFERENCES brand(id),
    -- Intellectual property. Never cleared automatically: clearing needs a named person
    -- and a stated legal basis (a license, ownership, public domain).
    ip_basis        text NOT NULL CHECK (ip_basis IN ('original', 'fan_art', 'public_domain',
                                                      'licensed', 'reference_inspired')),
    ip_references   jsonb NOT NULL DEFAULT '[]',  -- [{work, owner, elements}]
    commercial_status text NOT NULL DEFAULT 'exploration_only'
                    CHECK (commercial_status IN ('exploration_only', 'needs_rights_review',
                                                 'cleared', 'blocked')),
    cleared_by      text,
    clearance_basis text,
    cleared_at      timestamptz,
    status          text NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'shortlisted', 'favorite', 'archived', 'rejected')),
    created_by      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (commercial_status <> 'cleared'
           OR (cleared_by IS NOT NULL AND length(btrim(cleared_by)) > 0
               AND clearance_basis IS NOT NULL AND length(btrim(clearance_basis)) > 10
               AND cleared_at IS NOT NULL)),
    CHECK (ip_basis = 'original' OR ip_basis = 'public_domain'
           OR commercial_status <> 'cleared' OR clearance_basis IS NOT NULL),
    CHECK ((parent_artwork_id IS NULL) = (relation_to_parent IS NULL))
);
CREATE INDEX artwork_business_idx ON artwork (business_id, created_at DESC);
CREATE INDEX artwork_mode_idx ON artwork (business_id, mode);

-- The application role may never mark artwork cleared; only a person, through the
-- clearance command running as the owner role, can.
CREATE FUNCTION artwork_clearance_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.commercial_status = 'cleared'
       AND (TG_OP = 'INSERT' OR OLD.commercial_status IS DISTINCT FROM 'cleared')
       AND current_user = 'factory_app' THEN
        RAISE EXCEPTION 'artwork can only be cleared by a person, not by a workflow';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER artwork_clearance_guard BEFORE INSERT OR UPDATE ON artwork
    FOR EACH ROW EXECUTE FUNCTION artwork_clearance_guard();

-- Categories, tags and characters on artwork: many per artwork, the master file once.
CREATE TABLE artwork_tag (
    artwork_id  uuid NOT NULL REFERENCES artwork(id),
    business_id uuid NOT NULL REFERENCES business(id),
    kind        text NOT NULL CHECK (kind IN ('category', 'style', 'subject', 'theme', 'color',
                                              'technique', 'character')),
    value       text NOT NULL,
    assigned_by text NOT NULL,
    PRIMARY KEY (artwork_id, kind, value)
);
CREATE INDEX artwork_tag_value_idx ON artwork_tag (business_id, kind, value);
CREATE TABLE artwork_character (
    artwork_id   uuid NOT NULL REFERENCES artwork(id),
    character_id uuid NOT NULL REFERENCES character(id),
    PRIMARY KEY (artwork_id, character_id)
);
CREATE TABLE artwork_edge (
    from_artwork uuid NOT NULL REFERENCES artwork(id),
    to_artwork   uuid NOT NULL REFERENCES artwork(id),
    business_id  uuid NOT NULL REFERENCES business(id),
    kind         text NOT NULL CHECK (kind IN ('similar_to', 'near_duplicate_of', 'same_series')),
    score        numeric(5, 4),
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (from_artwork, to_artwork, kind)
);
CREATE TABLE artwork_feedback (
    id          bigserial PRIMARY KEY,
    artwork_id  uuid NOT NULL REFERENCES artwork(id),
    business_id uuid NOT NULL REFERENCES business(id),
    actor       text NOT NULL,
    rating      smallint CHECK (rating BETWEEN 1 AND 5),
    note        text NOT NULL DEFAULT '',
    created_at  timestamptz NOT NULL DEFAULT now()
);
-- Scores. Artistic merit and commercial suitability are kept apart on purpose.
CREATE TABLE artwork_evaluation (
    id           bigserial PRIMARY KEY,
    artwork_id   uuid NOT NULL REFERENCES artwork(id),
    business_id  uuid NOT NULL REFERENCES business(id),
    kind         text NOT NULL CHECK (kind IN ('artistic', 'commercial')),
    scores       jsonb NOT NULL,
    overall      numeric(4, 2),
    evaluator    text NOT NULL,
    operation_id uuid REFERENCES external_operation(id),
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- Collections group artwork and ideas (and later products) without copying them.
CREATE TABLE collection (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    brand_id    uuid REFERENCES brand(id),
    universe_id uuid REFERENCES universe(id),
    name        text NOT NULL,
    concept     text NOT NULL,
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE collection_member (
    collection_id uuid NOT NULL REFERENCES collection(id),
    business_id   uuid NOT NULL REFERENCES business(id),
    artwork_id    uuid REFERENCES artwork(id),
    idea_id       uuid,
    role          text,
    position      integer,
    CHECK ((artwork_id IS NULL) <> (idea_id IS NULL)),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id)
);
CREATE UNIQUE INDEX collection_member_uniq ON collection_member
    (collection_id, coalesce(artwork_id, idea_id));

-- Brand concept versions (the brand row itself is in 0001).
CREATE TABLE brand_concept (
    id           bigserial PRIMARY KEY,
    brand_id     uuid NOT NULL REFERENCES brand(id),
    business_id  uuid NOT NULL REFERENCES business(id),
    version      integer NOT NULL,
    concept      jsonb NOT NULL,
    prompt_version text NOT NULL,
    operation_id uuid REFERENCES external_operation(id),
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (brand_id, version)
);
CREATE TRIGGER brand_concept_append_only BEFORE UPDATE OR DELETE ON brand_concept
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

-- A product-specific version of an artwork. The master is never modified.
-- purpose 'mockup' is a picture of a product; 'production' is a file to make it with.
CREATE TABLE product_adaptation (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id  uuid NOT NULL REFERENCES business(id),
    artwork_id   uuid NOT NULL REFERENCES artwork(id),
    product_kind text NOT NULL,
    placement    text NOT NULL,
    method       text NOT NULL,
    purpose      text NOT NULL CHECK (purpose IN ('mockup', 'production')),
    asset_id     uuid NOT NULL REFERENCES asset(id),
    operations   jsonb NOT NULL DEFAULT '[]',  -- the transformations applied, in order
    status       text NOT NULL DEFAULT 'draft'
                 CHECK (status IN ('draft', 'approved', 'rejected')),
    created_by   text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- Creative modes: independently switched, limited and prioritized.
CREATE TABLE creative_mode (
    environment   text NOT NULL,
    name          text NOT NULL,
    kind          text NOT NULL CHECK (kind IN ('ideas', 'artwork', 'brand', 'universe',
                                                'adaptation')),
    enabled       boolean NOT NULL DEFAULT false,
    priority      integer NOT NULL DEFAULT 50,
    daily_limit   integer NOT NULL DEFAULT 0 CHECK (daily_limit >= 0),
    weekly_limit  integer NOT NULL DEFAULT 0 CHECK (weekly_limit >= 0),
    schedule      text,              -- null = on request only
    quality_min   numeric(4, 2),
    settings      jsonb NOT NULL DEFAULT '{}',
    updated_by    text NOT NULL,
    updated_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (environment, name)
);

GRANT SELECT, INSERT, UPDATE ON idea_structure, universe, character, artwork, artwork_tag,
    artwork_character, artwork_edge, artwork_feedback, artwork_evaluation, collection,
    collection_member, brand_concept, product_adaptation TO factory_app;
GRANT SELECT ON creative_mode TO factory_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO factory_app;

DO $$
DECLARE
    t text;
    cat text;
BEGIN
    FOREACH t IN ARRAY ARRAY['idea_structure', 'universe', 'character', 'artwork', 'artwork_tag',
                             'artwork_edge', 'artwork_feedback', 'artwork_evaluation',
                             'collection', 'collection_member', 'brand_concept',
                             'product_adaptation']
    LOOP
        cat := CASE WHEN t = 'idea_structure' THEN 'ideas'
                    WHEN t IN ('collection', 'collection_member') THEN 'catalog'
                    WHEN t = 'brand_concept' THEN 'brands'
                    ELSE 'design_assets' END;
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR SELECT TO factory_app '
                       'USING (app_can_read(business_id, %L))', t || '_read', t, cat);
        EXECUTE format('CREATE POLICY %I ON %I FOR INSERT TO factory_app '
                       'WITH CHECK (business_id = app_current_business())', t || '_insert', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR UPDATE TO factory_app '
                       'USING (business_id = app_current_business()) '
                       'WITH CHECK (business_id = app_current_business())', t || '_update', t);
    END LOOP;
END $$;
ALTER TABLE artwork_character ENABLE ROW LEVEL SECURITY;
CREATE POLICY artwork_character_read ON artwork_character FOR SELECT TO factory_app
    USING (EXISTS (SELECT 1 FROM artwork a WHERE a.id = artwork_id));
CREATE POLICY artwork_character_insert ON artwork_character FOR INSERT TO factory_app
    WITH CHECK (EXISTS (SELECT 1 FROM artwork a WHERE a.id = artwork_id
                        AND a.business_id = app_current_business()));
REVOKE DELETE ON brand_concept FROM factory_app;
