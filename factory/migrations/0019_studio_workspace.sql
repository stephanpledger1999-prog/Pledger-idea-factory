-- 0019: Creative Studio workspace (ADR 0025).
--
-- A studio design is a workspace around one piece of art. Every pass (generate from a
-- brief, refine a version, create variations) is recorded before it runs with the exact
-- controls, references and compiled instruction, and every image it makes becomes a
-- version: a child artwork with its parent version, so branches are kept and any version
-- can be the start of the next pass. The source artwork is never changed. Product layouts
-- (tee back, hat front, tumbler wrap) are made from a chosen version and kept apart from
-- the art; their production files and mockups are product_adaptation rows.

-- Versions use the artwork lineage that exists: refine -> 'revision', variation ->
-- 'variation', generate from a brief -> 'derived' from the design's source (if any).

CREATE TABLE studio_design (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id       uuid NOT NULL REFERENCES business(id),
    title             text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 120),
    brief             text NOT NULL DEFAULT '' CHECK (length(brief) <= 4000),
    mode              text NOT NULL,             -- creative mode whose caps the passes use
    source_artwork_id uuid REFERENCES artwork(id),
    lead_version_id   uuid,
    status            text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    created_by        text NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX studio_design_source_idx ON studio_design (source_artwork_id);

-- One recorded pass: what was asked, with what, compiled into which instruction.
CREATE TABLE studio_pass (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id     uuid NOT NULL REFERENCES business(id),
    design_id       uuid NOT NULL REFERENCES studio_design(id),
    action          text NOT NULL CHECK (action IN ('generate', 'refine', 'variation')),
    base_version_id uuid,
    controls        jsonb NOT NULL,   -- subject, composition, palette ... keep, change, avoid
    refs            jsonb NOT NULL DEFAULT '[]',  -- snapshot: [{id, asset_id, role, strength}]
    backend         text NOT NULL,
    model           text,
    capabilities    jsonb NOT NULL,   -- per control: direct, local, prompt or unsupported
    prompts         jsonb NOT NULL    -- the compiled instruction per output, as previewed
                    CHECK (jsonb_typeof(prompts) = 'array'
                           AND jsonb_array_length(prompts) BETWEEN 1 AND 4),
    status          text NOT NULL DEFAULT 'ready'
                    CHECK (status IN ('ready', 'running', 'done', 'partial', 'failed')),
    result          jsonb NOT NULL DEFAULT '{}',
    created_by      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    job_id          text,             -- the app job running it, so its end can settle it
    started_at      timestamptz,
    finished_at     timestamptz,
    CHECK ((action = 'generate') OR base_version_id IS NOT NULL)
);
CREATE INDEX studio_pass_design_idx ON studio_pass (design_id, created_at);

-- A version is an artwork with its place in the design's tree.
CREATE TABLE studio_version (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id       uuid NOT NULL REFERENCES business(id),
    design_id         uuid NOT NULL REFERENCES studio_design(id),
    number            integer NOT NULL CHECK (number >= 1),
    artwork_id        uuid NOT NULL REFERENCES artwork(id),
    parent_version_id uuid,
    pass_id           uuid REFERENCES studio_pass(id),
    action            text NOT NULL CHECK (action IN ('source', 'generate', 'refine',
                                                      'variation')),
    label             text NOT NULL DEFAULT '',
    checks            jsonb NOT NULL DEFAULT '{}',  -- palette compliance, background ...
    created_by        text NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (design_id, number),
    UNIQUE (design_id, artwork_id),
    UNIQUE (id, design_id),
    FOREIGN KEY (parent_version_id, design_id) REFERENCES studio_version(id, design_id),
    CHECK ((action = 'source') = (pass_id IS NULL))
);
ALTER TABLE studio_pass ADD FOREIGN KEY (base_version_id, design_id)
    REFERENCES studio_version(id, design_id);
-- The lead is always one of the design's own versions.
ALTER TABLE studio_design ADD CONSTRAINT studio_design_lead_fk
    FOREIGN KEY (lead_version_id, id) REFERENCES studio_version(id, design_id);

-- References: an image with a role and a strength (0-100).
CREATE TABLE studio_reference (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    design_id   uuid NOT NULL REFERENCES studio_design(id),
    asset_id    uuid NOT NULL REFERENCES asset(id),
    artwork_id  uuid REFERENCES artwork(id),       -- when the reference is library artwork
    role        text NOT NULL CHECK (role IN ('composition', 'subject', 'palette',
                                              'typography', 'style')),
    strength    smallint NOT NULL CHECK (strength BETWEEN 0 AND 100),
    note        text NOT NULL DEFAULT '' CHECK (length(note) <= 300),
    active      boolean NOT NULL DEFAULT true,
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX studio_reference_design_idx ON studio_reference (design_id);

-- A product layout made from one version. The art is only read.
CREATE TABLE studio_layout (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id        uuid NOT NULL REFERENCES business(id),
    design_id          uuid NOT NULL REFERENCES studio_design(id),
    version_id         uuid NOT NULL,
    artwork_id         uuid NOT NULL REFERENCES artwork(id),
    product            text NOT NULL CHECK (product IN ('tee_back', 'hat_front', 'tumbler_wrap')),
    equipment_model_id uuid REFERENCES equipment_model(id),
    process            text NOT NULL,
    print_area         jsonb NOT NULL,   -- {width_in, height_in, evidence, note}
    placement          jsonb NOT NULL,   -- {scale, offset_x_in, offset_y_in, repeat}
    checks             jsonb NOT NULL DEFAULT '{}',
    status             text NOT NULL DEFAULT 'draft'
                       CHECK (status IN ('draft', 'approved', 'rejected')),
    created_by         text NOT NULL,
    created_at         timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (version_id, design_id) REFERENCES studio_version(id, design_id)
);
CREATE INDEX studio_layout_design_idx ON studio_layout (design_id);

-- Production files and mockups of a layout are adaptations that point at it.
ALTER TABLE product_adaptation ADD COLUMN layout_id uuid REFERENCES studio_layout(id);

GRANT SELECT, INSERT, UPDATE ON studio_design, studio_pass, studio_version, studio_reference,
    studio_layout TO factory_app;
DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['studio_design', 'studio_pass', 'studio_version',
                             'studio_reference', 'studio_layout']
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
