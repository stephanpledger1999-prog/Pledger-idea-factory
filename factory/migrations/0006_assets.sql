-- 0006: creative assets with lineage (architecture review "Creative assets"; V-07).
-- Files live in a content-addressed store outside the database (portable, ADR 0003);
-- rows record what made each file, from which brief, and which file it was edited from.


CREATE TABLE asset (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id     uuid NOT NULL REFERENCES business(id),
    idea_id         uuid,
    brand_id        uuid REFERENCES brand(id),
    parent_id       uuid REFERENCES asset(id),
    kind            text NOT NULL CHECK (kind IN ('concept', 'mockup', 'edit', 'logo',
                                                  'pattern', 'packaging', 'apparel', 'other')),
    status          text NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'shortlisted', 'rejected', 'approved')),
    sha256          text NOT NULL,
    storage_path    text NOT NULL,   -- relative to the asset root
    mime            text NOT NULL,
    bytes           bigint NOT NULL CHECK (bytes > 0),
    width           integer,
    height          integer,
    brief           text NOT NULL,
    prompt          text NOT NULL,
    prompt_version  text NOT NULL,
    provider        text NOT NULL,
    model           text,
    operation_id    uuid REFERENCES external_operation(id),
    provider_ref    text,            -- e.g. Codex thread id
    license_terms   text NOT NULL,
    created_by      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id),
    UNIQUE (operation_id, sha256)
);
CREATE INDEX asset_idea_idx ON asset (idea_id);
CREATE INDEX asset_sha_idx ON asset (sha256);

-- A person's later edits are recorded, not overwritten (human contribution matters for
-- ownership and copyright questions).
CREATE TABLE asset_note (
    id         bigserial PRIMARY KEY,
    asset_id   uuid NOT NULL REFERENCES asset(id),
    actor      text NOT NULL,
    note       text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT, INSERT, UPDATE ON asset, asset_note TO factory_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO factory_app;
ALTER TABLE asset ENABLE ROW LEVEL SECURITY;
CREATE POLICY asset_read ON asset FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'design_assets'));
CREATE POLICY asset_insert ON asset FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
CREATE POLICY asset_update ON asset FOR UPDATE TO factory_app
    USING (business_id = app_current_business())
    WITH CHECK (business_id = app_current_business());
