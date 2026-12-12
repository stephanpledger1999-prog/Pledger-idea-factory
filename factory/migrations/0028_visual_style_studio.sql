-- Visual Style Studio (ADR 0034), shared with Artwork DNA (0029).
--
-- The built-in style library is seed data in generation/creative/visual_styles.py (stable
-- slugs such as realism, seinen, graphite, blackwork, distressed, pure_bw). This migration
-- holds what people add and keep:
--
--   visual_style            custom styles: described in words by a person, extracted from
--                           an image, or saved by Artwork DNA. `category` is open text
--                           (style, medium, tattoo, texture, color, custom, and whatever
--                           Artwork DNA needs: influence, movement, lighting ...).
--                           `aspects` says what the style shapes: {form, composition, line,
--                           shading, texture, color, mood, lettering} -> words.
--   visual_style_thumbnail  a real sample image per style (seed or custom), made by the
--                           style_thumbnails job; until then the app draws a swatch and says so.
--   visual_style_favorite   each person's favourite styles.
--   style_preset            named style combinations, and Artwork DNA's saved artistic
--                           styles, in one table. `blend` = {picks: [{key, influence 0-100,
--                           locked, excluded}], primary, palette, note}; `intensities` and
--                           `guidelines` are Artwork DNA's extra controls. `scope` says whose
--                           it is (person, project, brand, direction, collection).
--   style_preset_revision   every saved version of a preset.
--   style_memory            the blend last used per person, project, collection or brand,
--                           so selected styles persist across them.
--   visual_style_extraction what a look at an uploaded image found: a suggested blend of
--                           library styles and the summary (new traits are stored as
--                           visual_style rows with source 'extracted').
--   creative_direction.style_blend
--                           the saved direction's own blend.

CREATE TABLE visual_style (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id      uuid NOT NULL REFERENCES business(id),
    key              text NOT NULL CHECK (key ~ '^[a-z0-9_]{2,64}$'),
    category         text NOT NULL CHECK (category ~ '^[a-z_]{2,30}$'),
    name             text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 60),
    description      text NOT NULL DEFAULT '' CHECK (length(description) <= 400),
    look             text NOT NULL DEFAULT '' CHECK (length(look) <= 400),
    aspects          jsonb NOT NULL DEFAULT '{}',
    tags             jsonb NOT NULL DEFAULT '[]',
    swatch           jsonb NOT NULL DEFAULT '{}',
    chroma           integer CHECK (chroma BETWEEN 0 AND 3),
    source           text NOT NULL DEFAULT 'person'
                     CHECK (source IN ('person', 'extracted', 'dna')),
    source_asset_id  uuid REFERENCES asset(id),
    status           text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'retired')),
    created_by       text NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_by       text NOT NULL,
    updated_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_id, key)
);

CREATE TABLE visual_style_thumbnail (
    business_id  uuid NOT NULL REFERENCES business(id),
    style_key    text NOT NULL CHECK (style_key ~ '^[a-z0-9_]{2,64}$'),
    asset_id     uuid NOT NULL REFERENCES asset(id),
    prompt       text NOT NULL DEFAULT '' CHECK (length(prompt) <= 2000),
    made_by      text NOT NULL,
    made_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, style_key)
);

CREATE TABLE visual_style_favorite (
    business_id  uuid NOT NULL REFERENCES business(id),
    person       text NOT NULL CHECK (length(btrim(person)) BETWEEN 1 AND 80),
    style_key    text NOT NULL CHECK (style_key ~ '^[a-z0-9_]{2,64}$'),
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, person, style_key)
);

CREATE TABLE style_preset (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id         uuid NOT NULL REFERENCES business(id),
    name                text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 80),
    description         text NOT NULL DEFAULT '' CHECK (length(description) <= 600),
    blend               jsonb NOT NULL,
    intensities         jsonb NOT NULL DEFAULT '{}',
    guidelines          jsonb NOT NULL DEFAULT '{}',
    cover_artwork_id    uuid REFERENCES artwork(id) ON DELETE SET NULL,
    reference_asset_ids jsonb NOT NULL DEFAULT '[]',
    scope               text NOT NULL DEFAULT 'person'
                        CHECK (scope IN ('person', 'project', 'brand', 'direction',
                                         'collection')),
    scope_id            text NOT NULL DEFAULT '' CHECK (length(scope_id) <= 80),
    origin              text NOT NULL DEFAULT 'preset' CHECK (origin IN ('preset', 'dna')),
    revision            integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    status              text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    created_by          text NOT NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_by          text NOT NULL,
    updated_at          timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX style_preset_name_uniq ON style_preset (business_id, lower(name))
    WHERE status = 'active';

CREATE TABLE style_preset_revision (
    preset_id    uuid NOT NULL REFERENCES style_preset(id),
    business_id  uuid NOT NULL REFERENCES business(id),
    revision     integer NOT NULL CHECK (revision >= 1),
    name         text NOT NULL,
    blend        jsonb NOT NULL,
    intensities  jsonb NOT NULL DEFAULT '{}',
    guidelines   jsonb NOT NULL DEFAULT '{}',
    made_by      text NOT NULL,
    made_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (preset_id, revision)
);

CREATE TABLE style_memory (
    business_id  uuid NOT NULL REFERENCES business(id),
    scope        text NOT NULL CHECK (scope IN ('person', 'project', 'collection', 'brand')),
    scope_id     text NOT NULL CHECK (length(scope_id) BETWEEN 1 AND 80),
    blend        jsonb NOT NULL,
    updated_by   text NOT NULL,
    updated_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, scope, scope_id)
);

CREATE TABLE visual_style_extraction (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id   uuid NOT NULL REFERENCES business(id),
    asset_id      uuid NOT NULL REFERENCES asset(id),
    blend         jsonb NOT NULL,
    summary       text NOT NULL DEFAULT '' CHECK (length(summary) <= 1500),
    new_styles    jsonb NOT NULL DEFAULT '[]',
    backend       text NOT NULL,
    operation_id  text NOT NULL DEFAULT '',
    made_by       text NOT NULL,
    made_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX visual_style_extraction_asset_idx
    ON visual_style_extraction (business_id, asset_id, made_at DESC);

ALTER TABLE creative_direction ADD COLUMN style_blend jsonb NOT NULL DEFAULT '{}';

GRANT SELECT, INSERT, UPDATE ON visual_style, style_preset, style_preset_revision,
    visual_style_extraction TO factory_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON visual_style_thumbnail, visual_style_favorite,
    style_memory TO factory_app;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['visual_style', 'visual_style_thumbnail', 'visual_style_favorite',
                             'style_preset', 'style_preset_revision', 'style_memory',
                             'visual_style_extraction']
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
    FOREACH t IN ARRAY ARRAY['visual_style_thumbnail', 'visual_style_favorite', 'style_memory']
    LOOP
        EXECUTE format('CREATE POLICY %I ON %I FOR DELETE TO factory_app '
                       'USING (business_id = app_current_business())', t || '_delete', t);
    END LOOP;
END $$;
