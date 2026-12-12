-- Artwork DNA and creative style inheritance (ADR 0035).
--
-- artwork_dna: what an image-reading critic observed in one finished image (an artwork or
--   an uploaded reference asset): influence distributions, intensity scores, measured pixel
--   properties, manufacturing notes and how the image compares with its original brief.
--   Append-only: a new analysis is a new row; the latest per image is current.
-- dna_profile: an editable creative profile: a person's adjustment of an artwork's DNA, a
--   blend of several, a project's or brand's aggregate (optionally its signature identity)
--   a person's preference profile, or the full profile behind a saved style ('style'). The observed analysis it started from is never
--   changed; every save is a revision in dna_profile_revision.
-- dna_generation: one "Generate Using Artwork DNA" request: the requested profile as it was
--   at that moment, what to keep and change, the fidelity, and the guidance text the run
--   read. dna_result links each artwork the run made to the observed DNA of that artwork
--   and the requested-versus-observed comparison.
-- style_preset.dna_profile_id: a saved artistic style made from DNA keeps the full
--   category profile behind it (style_preset is the shared saved-style table of the Visual
--   Style Studio, migration 0028).

CREATE TABLE artwork_dna (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id    uuid NOT NULL REFERENCES business(id),
    artwork_id     uuid REFERENCES artwork(id),
    asset_id       uuid REFERENCES asset(id),
    profile        jsonb NOT NULL,                 -- observed: distributions, intensities, ...
    measured       jsonb NOT NULL DEFAULT '{}',    -- computed from the pixels
    brief_text     text NOT NULL DEFAULT '' CHECK (length(brief_text) <= 4000),
    requested      boolean NOT NULL DEFAULT false, -- analysed as the result of a DNA request
    backend        text NOT NULL,
    model          text,
    prompt_version text NOT NULL,
    operation_id   uuid REFERENCES external_operation(id),
    created_by     text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(artwork_id, asset_id) = 1)
);
CREATE INDEX artwork_dna_artwork_idx ON artwork_dna (artwork_id, created_at DESC);
CREATE INDEX artwork_dna_asset_idx ON artwork_dna (asset_id, created_at DESC);
CREATE TRIGGER artwork_dna_append_only BEFORE UPDATE OR DELETE ON artwork_dna
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

CREATE TABLE dna_profile (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id    uuid NOT NULL REFERENCES business(id),
    name           text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
    description    text NOT NULL DEFAULT '' CHECK (length(description) <= 600),
    kind           text NOT NULL CHECK (kind IN ('artwork', 'blend', 'project', 'brand',
                                                 'preference', 'style')),
    artwork_id     uuid REFERENCES artwork(id),
    project_id     uuid REFERENCES collection(id),
    brand_id       uuid REFERENCES brand(id),
    person         text CHECK (length(person) <= 80),
    source_dna_id  uuid REFERENCES artwork_dna(id),     -- the observed analysis it began from
    parent_id      uuid REFERENCES dna_profile(id),     -- copied or derived from
    sources        jsonb NOT NULL DEFAULT '[]',         -- blends/aggregates: what went in
    profile        jsonb NOT NULL,
    conflicts      jsonb NOT NULL DEFAULT '[]',
    signature      boolean NOT NULL DEFAULT false,      -- the brand's/project's identity
    revision       integer NOT NULL DEFAULT 1,
    status         text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    created_by     text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_by     text NOT NULL,
    updated_at     timestamptz NOT NULL DEFAULT now(),
    CHECK (kind <> 'artwork' OR artwork_id IS NOT NULL),
    CHECK (kind <> 'project' OR project_id IS NOT NULL),
    CHECK (kind <> 'brand' OR brand_id IS NOT NULL),
    CHECK (NOT signature OR kind IN ('project', 'brand'))
);
CREATE INDEX dna_profile_artwork_idx ON dna_profile (artwork_id) WHERE status = 'active';
CREATE INDEX dna_profile_project_idx ON dna_profile (project_id) WHERE status = 'active';
CREATE INDEX dna_profile_brand_idx ON dna_profile (brand_id) WHERE status = 'active';
-- One signature identity per brand and per project.
CREATE UNIQUE INDEX dna_profile_brand_signature ON dna_profile (brand_id)
    WHERE signature AND status = 'active' AND kind = 'brand';
CREATE UNIQUE INDEX dna_profile_project_signature ON dna_profile (project_id)
    WHERE signature AND status = 'active' AND kind = 'project';

CREATE TABLE dna_profile_revision (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    business_id uuid NOT NULL REFERENCES business(id),
    profile_id  uuid NOT NULL REFERENCES dna_profile(id),
    revision    integer NOT NULL,
    name        text NOT NULL,
    profile     jsonb NOT NULL,
    note        text NOT NULL DEFAULT '' CHECK (length(note) <= 300),
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (profile_id, revision)
);
CREATE TRIGGER dna_profile_revision_append_only BEFORE UPDATE OR DELETE ON dna_profile_revision
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

CREATE TABLE dna_generation (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id       uuid NOT NULL REFERENCES business(id),
    run_id            uuid REFERENCES generation_run(id),
    profile_id        uuid REFERENCES dna_profile(id),
    source_artwork_id uuid REFERENCES artwork(id),
    source_dna_id     uuid REFERENCES artwork_dna(id),
    style_preset_id   uuid REFERENCES style_preset(id),  -- a saved style it came from
    requested         jsonb NOT NULL,                  -- the profile at request time
    keep              jsonb NOT NULL DEFAULT '[]',
    change            jsonb NOT NULL DEFAULT '[]',
    fidelity          text NOT NULL CHECK (fidelity IN ('close', 'balanced', 'experimental')),
    guidance          text NOT NULL,
    subject           text NOT NULL DEFAULT '' CHECK (length(subject) <= 1500),
    analyze_results   boolean NOT NULL DEFAULT true,
    created_by        text NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX dna_generation_run_idx ON dna_generation (run_id);
CREATE INDEX dna_generation_source_idx ON dna_generation (source_artwork_id);

CREATE TABLE dna_result (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    business_id     uuid NOT NULL REFERENCES business(id),
    generation_id   uuid NOT NULL REFERENCES dna_generation(id),
    artwork_id      uuid NOT NULL REFERENCES artwork(id),
    observed_dna_id uuid REFERENCES artwork_dna(id),
    comparison      jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    compared_at     timestamptz,
    UNIQUE (generation_id, artwork_id)
);
CREATE INDEX dna_result_artwork_idx ON dna_result (artwork_id);

-- A saved artistic style made from DNA keeps the full category profile behind it.
ALTER TABLE style_preset ADD COLUMN dna_profile_id uuid REFERENCES dna_profile(id);

GRANT SELECT, INSERT ON artwork_dna, dna_profile_revision TO factory_app;
GRANT SELECT, INSERT, UPDATE ON dna_profile, dna_generation, dna_result TO factory_app;
REVOKE DELETE, UPDATE ON artwork_dna, dna_profile_revision FROM factory_app;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['artwork_dna', 'dna_profile', 'dna_profile_revision',
                             'dna_generation', 'dna_result']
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
