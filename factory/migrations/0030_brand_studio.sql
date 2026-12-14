-- Brand Studio (ADR 0037): brand management, versioned identity sections with locks,
-- brand assets with versions and an official version, a universal approval status with
-- locks, a recoverable trash, featured members and a typography reference role.
--
-- Nothing here deletes or rewrites existing rows: brands, projects, artwork and settings
-- keep their meaning. Every brand starts 'active'.

-- Brand housekeeping. lifecycle_stage stays the incubation stage (concept, identity, ...);
-- status is whether the brand is in use, put away, or in the trash.
ALTER TABLE brand
    ADD COLUMN status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'archived', 'trashed', 'deleted')),
    ADD COLUMN status_changed_at timestamptz,
    ADD COLUMN status_changed_by text,
    ADD COLUMN duplicated_from uuid REFERENCES brand(id),
    ADD COLUMN created_by text,
    ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now();

-- One identity section's versions (name, slogan, story, palette, typography, ...).
-- Append-only: an edit, a regeneration or a restore adds a version; nothing is overwritten.
CREATE TABLE brand_section_version (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    business_id  uuid NOT NULL REFERENCES business(id),
    brand_id     uuid NOT NULL REFERENCES brand(id),
    section      text NOT NULL CHECK (section ~ '^[a-z_]{2,40}$'),
    version      integer NOT NULL CHECK (version >= 1),
    content      jsonb NOT NULL,
    source       text NOT NULL CHECK (source IN ('person', 'ai', 'imported', 'restored')),
    note         text NOT NULL DEFAULT '' CHECK (length(note) <= 500),
    operation_id uuid REFERENCES external_operation(id),
    created_by   text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (brand_id, section, version)
);
CREATE TRIGGER brand_section_version_append_only BEFORE UPDATE OR DELETE
    ON brand_section_version FOR EACH ROW EXECUTE FUNCTION forbid_change();

-- Which version of a section is current (a person may pick an older one) and whether the
-- section is locked against AI changes.
CREATE TABLE brand_section (
    brand_id        uuid NOT NULL REFERENCES brand(id),
    business_id     uuid NOT NULL REFERENCES business(id),
    section         text NOT NULL CHECK (section ~ '^[a-z_]{2,40}$'),
    current_version integer NOT NULL,
    locked          boolean NOT NULL DEFAULT false,
    locked_by       text,
    locked_at       timestamptz,
    updated_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (brand_id, section),
    FOREIGN KEY (brand_id, section, current_version)
        REFERENCES brand_section_version (brand_id, section, version)
);

-- A brand asset slot: primary logo, wordmark, neck label, reference image, ...
CREATE TABLE brand_asset (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id      uuid NOT NULL REFERENCES business(id),
    brand_id         uuid NOT NULL REFERENCES brand(id),
    role             text NOT NULL CHECK (role IN (
                         'primary_logo', 'secondary_logo', 'wordmark', 'emblem', 'monogram',
                         'sleeve_graphic', 'neck_label', 'pattern', 'typography', 'palette',
                         'packaging', 'hero_artwork', 'reference', 'other')),
    name             text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
    notes            text NOT NULL DEFAULT '' CHECK (length(notes) <= 2000),
    -- What generation must keep exactly (e.g. "the lettering, spelling and letterforms").
    preserve         text NOT NULL DEFAULT '' CHECK (length(preserve) <= 1000),
    official_version integer,
    position         integer NOT NULL DEFAULT 0,
    state            text NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'trashed')),
    created_by       text NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX brand_asset_brand_idx ON brand_asset (brand_id, role, position);

-- Every version of an asset. Append-only: replacing, editing or regenerating adds one,
-- so the original is always kept.
CREATE TABLE brand_asset_version (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    business_id    uuid NOT NULL REFERENCES business(id),
    brand_asset_id uuid NOT NULL REFERENCES brand_asset(id),
    version        integer NOT NULL CHECK (version >= 1),
    asset_id       uuid REFERENCES asset(id),
    artwork_id     uuid REFERENCES artwork(id),
    data           jsonb NOT NULL DEFAULT '{}',   -- palette swatches, font specs, ...
    source         text NOT NULL CHECK (source IN ('upload', 'artwork', 'generated', 'edited',
                                                   'imported', 'restored', 'person')),
    note           text NOT NULL DEFAULT '' CHECK (length(note) <= 500),
    created_by     text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (brand_asset_id, version),
    CHECK (asset_id IS NOT NULL OR artwork_id IS NOT NULL OR data <> '{}'::jsonb)
);
CREATE TRIGGER brand_asset_version_append_only BEFORE UPDATE OR DELETE
    ON brand_asset_version FOR EACH ROW EXECUTE FUNCTION forbid_change();
ALTER TABLE brand_asset ADD CONSTRAINT brand_asset_official_fkey
    FOREIGN KEY (id, official_version) REFERENCES brand_asset_version (brand_asset_id, version)
    DEFERRABLE INITIALLY DEFERRED;

-- The creative approval status of anything a person approves (artwork, a brand asset, a
-- Studio design, a product layout, a showcase). Locked = the AI may not change it until a
-- person unlocks it.
CREATE TABLE approval_state (
    business_id  uuid NOT NULL REFERENCES business(id),
    subject_kind text NOT NULL CHECK (subject_kind IN ('artwork', 'brand_asset',
                                                       'studio_design', 'layout', 'showcase')),
    subject_id   uuid NOT NULL,
    status       text NOT NULL CHECK (status IN ('concept', 'draft', 'needs_revision',
                     'shortlisted', 'approved', 'official', 'production_ready', 'archived',
                     'rejected')),
    locked       boolean NOT NULL DEFAULT false,
    note         text NOT NULL DEFAULT '' CHECK (length(note) <= 500),
    set_by       text NOT NULL,
    set_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (subject_kind, subject_id)
);
CREATE TABLE approval_event (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    business_id  uuid NOT NULL REFERENCES business(id),
    subject_kind text NOT NULL,
    subject_id   uuid NOT NULL,
    status       text NOT NULL,
    locked       boolean NOT NULL,
    note         text NOT NULL DEFAULT '',
    set_by       text NOT NULL,
    set_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX approval_event_subject_idx ON approval_event (subject_kind, subject_id, set_at);
CREATE TRIGGER approval_event_append_only BEFORE UPDATE OR DELETE ON approval_event
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

-- Recoverable trash. What was removed is kept as it was (payload) until a person restores
-- it or confirms a permanent delete. Removing never touches the original artwork or file.
CREATE TABLE trash_item (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id  uuid NOT NULL REFERENCES business(id),
    kind         text NOT NULL CHECK (kind IN ('brand', 'brand_asset', 'member', 'collection')),
    subject_id   uuid NOT NULL,
    container_id uuid,                      -- the project/collection a member was in
    brand_id     uuid REFERENCES brand(id),
    label        text NOT NULL DEFAULT '' CHECK (length(label) <= 200),
    payload      jsonb NOT NULL DEFAULT '{}',
    removed_by   text NOT NULL,
    removed_at   timestamptz NOT NULL DEFAULT now(),
    restored_by  text,
    restored_at  timestamptz,
    purged_by    text,
    purged_at    timestamptz,
    CHECK (restored_at IS NULL OR purged_at IS NULL)
);
CREATE INDEX trash_item_open_idx ON trash_item (business_id, removed_at DESC)
    WHERE restored_at IS NULL AND purged_at IS NULL;

-- Featured members; typography as a creative-memory role; trashed collections.
ALTER TABLE collection_member ADD COLUMN featured boolean NOT NULL DEFAULT false;
-- A person's note about why a piece is in a brand ("the reclining figure", "texture only").
ALTER TABLE collection_member ADD COLUMN member_note text NOT NULL DEFAULT ''
    CHECK (length(member_note) <= 500);
ALTER TABLE collection_member DROP CONSTRAINT collection_member_reference_role_check;
ALTER TABLE collection_member ADD CONSTRAINT collection_member_reference_role_check
    CHECK (reference_role IN ('primary', 'style', 'subject', 'character', 'composition',
                              'color', 'typography', 'supporting', 'excluded'));
ALTER TABLE collection DROP CONSTRAINT collection_status_check;
ALTER TABLE collection ADD CONSTRAINT collection_status_check
    CHECK (status IN ('active', 'archived', 'trashed'));

-- A Studio design made for a brand: its passes carry the brand's rules and memory, and what
-- it makes belongs to the brand.
ALTER TABLE studio_design ADD COLUMN brand_id uuid REFERENCES brand(id);
CREATE INDEX studio_design_brand_idx ON studio_design (brand_id) WHERE brand_id IS NOT NULL;

GRANT SELECT, INSERT ON brand_section_version, brand_asset_version, approval_event
    TO factory_app;
REVOKE UPDATE, DELETE ON brand_section_version, brand_asset_version, approval_event
    FROM factory_app;
GRANT SELECT, INSERT, UPDATE ON brand_section, brand_asset, approval_state, trash_item
    TO factory_app;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['brand_section_version', 'brand_section', 'brand_asset',
                             'brand_asset_version', 'approval_state', 'approval_event',
                             'trash_item']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR SELECT TO factory_app '
                       'USING (app_can_read(business_id, %L))', t || '_read', t, 'brands');
        EXECUTE format('CREATE POLICY %I ON %I FOR INSERT TO factory_app '
                       'WITH CHECK (business_id = app_current_business())', t || '_insert', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR UPDATE TO factory_app '
                       'USING (business_id = app_current_business()) '
                       'WITH CHECK (business_id = app_current_business())', t || '_update', t);
    END LOOP;
END $$;
