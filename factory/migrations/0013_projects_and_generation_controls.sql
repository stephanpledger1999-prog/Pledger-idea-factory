-- 0013: Creative Projects and the Generation Control Center (ADR 0020).
--
-- Projects reuse the existing `collection` and `collection_member` tables (0008): a member
-- row points at the artwork, idea, image, brand, character, universe or product version it
-- groups, so one file can sit in many projects without being copied. New here: the
-- creative-area taxonomy, inclusion/exclusion rules, presets, recorded generation runs with
-- their exact configuration, output lineage, exclusion violations and project proposals.

-- Projects ----------------------------------------------------------------------------
ALTER TABLE collection
    ADD COLUMN kind text NOT NULL DEFAULT 'collection'
        CHECK (kind IN ('collection', 'project', 'album', 'board')),
    ADD COLUMN description text NOT NULL DEFAULT '',
    ADD COLUMN folder text,
    ADD COLUMN cover_artwork_id uuid REFERENCES artwork(id),
    ADD COLUMN status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    -- Where generated outputs go: straight into the project, or a review queue first.
    ADD COLUMN intake text NOT NULL DEFAULT 'review' CHECK (intake IN ('auto', 'review')),
    -- {"enabled": bool, "per_run": int, "weekly_limit": int, "outputs": [...]}
    ADD COLUMN autonomy jsonb NOT NULL DEFAULT '{"enabled": false}',
    ADD COLUMN parent_collection_id uuid REFERENCES collection(id),
    ADD COLUMN updated_at timestamptz NOT NULL DEFAULT now();
CREATE INDEX collection_kind_idx ON collection (business_id, kind, status);

ALTER TABLE collection_member
    ADD COLUMN id uuid NOT NULL DEFAULT gen_random_uuid(),
    ADD COLUMN asset_id uuid REFERENCES asset(id),
    ADD COLUMN brand_id uuid REFERENCES brand(id),
    ADD COLUMN character_id uuid REFERENCES character(id),
    ADD COLUMN universe_id uuid REFERENCES universe(id),
    ADD COLUMN adaptation_id uuid REFERENCES product_adaptation(id),
    ADD COLUMN note text CHECK (note IS NULL OR length(btrim(note)) BETWEEN 3 AND 4000),
    ADD COLUMN reference_role text NOT NULL DEFAULT 'supporting'
        CHECK (reference_role IN ('primary', 'style', 'subject', 'character', 'composition',
                                  'color', 'supporting', 'excluded')),
    ADD COLUMN reference_strength numeric(3, 2) NOT NULL DEFAULT 0.50
        CHECK (reference_strength BETWEEN 0 AND 1),
    ADD COLUMN state text NOT NULL DEFAULT 'member'
        CHECK (state IN ('member', 'pending', 'declined')),
    ADD COLUMN source_run_id uuid,
    ADD COLUMN added_by text NOT NULL DEFAULT 'unknown',
    ADD COLUMN added_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE collection_member ADD PRIMARY KEY (id);
ALTER TABLE collection_member DROP CONSTRAINT collection_member_check;
ALTER TABLE collection_member ADD CONSTRAINT collection_member_one_target CHECK (
    num_nonnulls(artwork_id, idea_id, asset_id, brand_id, character_id, universe_id,
                 adaptation_id, note) = 1);
DROP INDEX collection_member_uniq;
CREATE UNIQUE INDEX collection_member_uniq ON collection_member (collection_id,
    coalesce(artwork_id, idea_id, asset_id, brand_id, character_id, universe_id, adaptation_id))
    WHERE note IS NULL;
CREATE INDEX collection_member_artwork_idx ON collection_member (artwork_id);
CREATE INDEX collection_member_idea_idx ON collection_member (idea_id);

-- Creative profile (concept profile) of a project, an artwork, an idea or a brand:
-- versioned, append-only; a person's edit is a new version.
CREATE TABLE creative_profile (
    id            bigserial PRIMARY KEY,
    business_id   uuid NOT NULL REFERENCES business(id),
    collection_id uuid REFERENCES collection(id),
    artwork_id    uuid REFERENCES artwork(id),
    idea_id       uuid,
    brand_id      uuid REFERENCES brand(id),
    subject_key   text NOT NULL,                  -- kind:id, for versioning
    version       integer NOT NULL,
    profile       jsonb NOT NULL,
    source        text NOT NULL CHECK (source IN ('analysis', 'edited')),
    visual        boolean NOT NULL DEFAULT false,   -- images were actually looked at
    member_ids    jsonb NOT NULL DEFAULT '[]',      -- what it was built from
    operation_ids jsonb NOT NULL DEFAULT '[]',
    created_by    text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(collection_id, artwork_id, idea_id, brand_id) = 1),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id),
    UNIQUE (subject_key, version)
);
CREATE TRIGGER creative_profile_append_only BEFORE UPDATE OR DELETE ON creative_profile
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

-- Where a brand came from: the artwork, idea or project it was developed from. One source
-- can lead to many brands, and a brand to many sources; the source is never changed.
CREATE TABLE brand_source (
    brand_id      uuid NOT NULL REFERENCES brand(id),
    business_id   uuid NOT NULL REFERENCES business(id),
    artwork_id    uuid REFERENCES artwork(id),
    idea_id       uuid,
    collection_id uuid REFERENCES collection(id),
    relation      text NOT NULL CHECK (relation IN ('signature', 'inspiration', 'added')),
    options       jsonb NOT NULL DEFAULT '{}',
    run_id        uuid,
    created_by    text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(artwork_id, idea_id, collection_id) = 1),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id)
);
CREATE UNIQUE INDEX brand_source_uniq ON brand_source
    (brand_id, coalesce(artwork_id, idea_id, collection_id));

-- Preliminary screening of generated names and slogans. Never legal clearance: it records
-- what was checked, how, and what still has to be checked by a person before launch.
CREATE TABLE name_screening (
    id           bigserial PRIMARY KEY,
    business_id  uuid NOT NULL REFERENCES business(id),
    brand_id     uuid REFERENCES brand(id),
    subject      text NOT NULL,
    kind         text NOT NULL CHECK (kind IN ('brand_name', 'slogan', 'product_name')),
    risk         text NOT NULL CHECK (risk IN ('low', 'medium', 'high', 'unknown')),
    findings     jsonb NOT NULL DEFAULT '[]',
    method       text NOT NULL,          -- e.g. local registry + model knowledge, no web search
    still_needed text NOT NULL,
    operation_id uuid REFERENCES external_operation(id),
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX name_screening_brand_idx ON name_screening (brand_id);

-- Creative areas: a searchable hierarchy that the factory may extend ----------------------
CREATE TABLE creative_area (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    parent_id   uuid REFERENCES creative_area(id),
    slug        text NOT NULL CHECK (slug ~ '^[a-z0-9][a-z0-9_]{0,79}$'),
    name        text NOT NULL,
    kind        text NOT NULL CHECK (kind IN ('category', 'area', 'style', 'subject',
                                              'product_type', 'material', 'process',
                                              'franchise', 'industry', 'audience', 'keyword')),
    synonyms    text[] NOT NULL DEFAULT '{}',
    description text NOT NULL DEFAULT '',
    origin      text NOT NULL CHECK (origin IN ('seed', 'discovered', 'custom')),
    status      text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'retired')),
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_id, slug),
    CHECK (parent_id IS NULL OR parent_id <> id)
);
CREATE INDEX creative_area_parent_idx ON creative_area (parent_id);

-- Inclusion and exclusion rules that persist: global, per project, per creative mode and
-- per brand. Run and preset selections live in their stored configuration.
CREATE TABLE area_rule (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    scope       text NOT NULL CHECK (scope IN ('global', 'project', 'mode', 'brand')),
    scope_ref   text NOT NULL DEFAULT '',
    effect      text NOT NULL CHECK (effect IN ('include', 'exclude')),
    area_id     uuid REFERENCES creative_area(id),
    keyword     text CHECK (keyword IS NULL OR length(btrim(keyword)) BETWEEN 2 AND 80),
    strength    text NOT NULL DEFAULT 'strict' CHECK (strength IN ('strict', 'soft')),
    -- An include that deliberately overrides an exclusion of one of its ancestors.
    exception   boolean NOT NULL DEFAULT false,
    weight      numeric(5, 2) NOT NULL DEFAULT 1 CHECK (weight > 0),
    state       text NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'suspended')),
    suspended_until timestamptz,
    note        text NOT NULL DEFAULT '',
    created_by  text NOT NULL,
    created_by_kind text NOT NULL CHECK (created_by_kind IN ('person', 'factory')),
    updated_by  text NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(area_id, keyword) = 1),
    CHECK ((scope = 'global') = (scope_ref = '')),
    CHECK (NOT exception OR effect = 'include')
);
CREATE UNIQUE INDEX area_rule_uniq ON area_rule
    (business_id, scope, scope_ref, coalesce(area_id::text, lower(keyword)));

-- A rule a person made can only be changed or removed by a person: the session must name
-- the person (app.person), which only the command center sets, inside its request
-- transaction, after it has checked the operator. Workflows never set it, so the factory's
-- own code can't create, lift or change a person's exclusion. (This guards the factory's
-- code paths; it is not a defence against someone who can run SQL as the app role.)
CREATE FUNCTION area_rule_person_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    person text := coalesce(current_setting('app.person', true), '');
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.created_by_kind = 'person' AND person = '' THEN
            RAISE EXCEPTION 'only a person can create this rule';
        END IF;
        IF NEW.scope = 'global' AND NEW.effect = 'exclude' AND person = '' THEN
            RAISE EXCEPTION 'global exclusions are made by a person, not by the factory';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.created_by_kind = 'person' AND person = '' THEN
        RAISE EXCEPTION 'a rule made by a person can only be changed by a person';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER area_rule_person_guard BEFORE INSERT OR UPDATE OR DELETE ON area_rule
    FOR EACH ROW EXECUTE FUNCTION area_rule_person_guard();

-- The factory may suggest an exclusion (for example after repeated low ratings); only a
-- person turns a suggestion into a rule.
CREATE TABLE exclusion_suggestion (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    area_id     uuid REFERENCES creative_area(id),
    keyword     text,
    reason      text NOT NULL,
    evidence    jsonb NOT NULL DEFAULT '{}',
    status      text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'accepted', 'dismissed')),
    decided_by  text,
    decided_at  timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(area_id, keyword) = 1)
);
CREATE UNIQUE INDEX exclusion_suggestion_open ON exclusion_suggestion
    (business_id, coalesce(area_id::text, lower(keyword))) WHERE status = 'pending';

-- Presets and runs ------------------------------------------------------------------
CREATE TABLE generation_preset (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    name        text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 80),
    description text NOT NULL DEFAULT '',
    config      jsonb NOT NULL,
    action      text,           -- contextual action the preset was saved from, if any
    schedule    text CHECK (schedule IS NULL OR schedule IN ('hourly', 'daily', 'weekly')),
    schedule_enabled boolean NOT NULL DEFAULT false,
    schedule_authorized_by text,
    last_scheduled_run_at timestamptz,
    created_by  text NOT NULL,
    updated_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_id, name),
    CHECK (NOT schedule_enabled OR (schedule IS NOT NULL AND schedule_authorized_by IS NOT NULL))
);

CREATE TABLE generation_run (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    preset_id   uuid REFERENCES generation_preset(id),
    project_id  uuid REFERENCES collection(id),
    action      text,                    -- project action, when started from a project
    config      jsonb NOT NULL,          -- exactly what was asked for
    resolved    jsonb NOT NULL DEFAULT '{}',  -- effective areas, exclusions, plan, references
    conflicts   jsonb NOT NULL DEFAULT '[]',
    status      text NOT NULL DEFAULT 'queued'
                CHECK (status IN ('queued', 'running', 'done', 'partial', 'blocked', 'failed',
                                  'stopped')),
    summary     jsonb NOT NULL DEFAULT '{}',
    requested_by text NOT NULL,
    origin      text NOT NULL DEFAULT 'manual' CHECK (origin IN ('manual', 'schedule',
                                                                 'autonomous')),
    job_id      text,
    current_slice smallint,              -- slice being made now; outputs record it
    calls_used  integer NOT NULL DEFAULT 0,  -- external calls so far, across resumes
    created_at  timestamptz NOT NULL DEFAULT now(),
    started_at  timestamptz,
    finished_at timestamptz
);
CREATE INDEX generation_run_recent_idx ON generation_run (business_id, created_at DESC);
CREATE INDEX generation_run_project_idx ON generation_run (project_id, created_at DESC);
ALTER TABLE collection_member ADD CONSTRAINT collection_member_source_run_fkey
    FOREIGN KEY (source_run_id) REFERENCES generation_run(id);
ALTER TABLE brand_source ADD CONSTRAINT brand_source_run_fkey
    FOREIGN KEY (run_id) REFERENCES generation_run(id);

-- What each run made and where it came from (lineage).
CREATE TABLE generation_output (
    id          bigserial PRIMARY KEY,
    run_id      uuid NOT NULL REFERENCES generation_run(id),
    business_id uuid NOT NULL REFERENCES business(id),
    output_type text NOT NULL,
    artwork_id  uuid REFERENCES artwork(id),
    idea_id     uuid,
    asset_id    uuid REFERENCES asset(id),
    brand_id    uuid REFERENCES brand(id),
    universe_id uuid REFERENCES universe(id),
    novelty     text NOT NULL CHECK (novelty IN ('variation', 'new_concept', 'combination',
                                                 'collection_piece', 'adaptation')),
    source_member_ids jsonb NOT NULL DEFAULT '[]',
    source_ids  jsonb NOT NULL DEFAULT '[]',   -- artwork/idea ids it was made from
    area_slugs  jsonb NOT NULL DEFAULT '[]',
    slice_no    smallint,       -- which planned slice of the run made it (for resuming)
    state       text NOT NULL DEFAULT 'accepted'
                CHECK (state IN ('accepted', 'quarantined', 'pending_review')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(artwork_id, idea_id, asset_id, brand_id, universe_id) = 1),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id)
);
CREATE INDEX generation_output_run_idx ON generation_output (run_id);
CREATE UNIQUE INDEX generation_output_uniq ON generation_output
    (run_id, coalesce(artwork_id, idea_id, asset_id, brand_id, universe_id));

-- Automatic categorization into creative areas.
CREATE TABLE area_assignment (
    area_id     uuid NOT NULL REFERENCES creative_area(id),
    business_id uuid NOT NULL REFERENCES business(id),
    artwork_id  uuid REFERENCES artwork(id),
    idea_id     uuid,
    confidence  numeric(3, 2),
    assigned_by text NOT NULL,
    run_id      uuid REFERENCES generation_run(id),
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(artwork_id, idea_id) = 1),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id)
);
CREATE UNIQUE INDEX area_assignment_uniq ON area_assignment
    (area_id, coalesce(artwork_id, idea_id));

-- Every exclusion check that found something, at whichever stage found it.
CREATE TABLE exclusion_violation (
    id          bigserial PRIMARY KEY,
    business_id uuid NOT NULL REFERENCES business(id),
    run_id      uuid REFERENCES generation_run(id),
    artwork_id  uuid REFERENCES artwork(id),
    idea_id     uuid,
    asset_id    uuid REFERENCES asset(id),  -- a mockup or character sheet that was checked
    subject     text NOT NULL,          -- title of the brief, idea or artwork checked
    rule        jsonb NOT NULL,         -- scope, area or keyword, strength
    stage       text NOT NULL CHECK (stage IN ('pre_generation', 'keyword', 'semantic',
                                               'visual')),
    severity    text NOT NULL CHECK (severity IN ('core', 'incidental')),
    detail      text NOT NULL,
    action      text NOT NULL CHECK (action IN ('rejected_brief', 'quarantined', 'allowed',
                                                'blocked_run')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id)
);
CREATE INDEX exclusion_violation_run_idx ON exclusion_violation (run_id);

-- Characters a run's exclusions rejected stay on record but out of the universe until a
-- person releases them. (Brands use lifecycle_stage = 'quarantined' the same way.)
ALTER TABLE character ADD COLUMN status text NOT NULL DEFAULT 'active'
    CHECK (status IN ('active', 'quarantined'));
ALTER TABLE universe DROP CONSTRAINT universe_status_check;
ALTER TABLE universe ADD CONSTRAINT universe_status_check
    CHECK (status IN ('exploring', 'developing', 'established', 'dormant', 'quarantined'));

-- Quarantine: kept (never deleted) but out of the library until a person releases it.
ALTER TABLE artwork DROP CONSTRAINT artwork_status_check;
ALTER TABLE artwork ADD CONSTRAINT artwork_status_check CHECK (status IN
    ('draft', 'shortlisted', 'favorite', 'archived', 'rejected', 'quarantined'));
ALTER TABLE asset DROP CONSTRAINT asset_status_check;
ALTER TABLE asset ADD CONSTRAINT asset_status_check CHECK (status IN
    ('draft', 'shortlisted', 'rejected', 'approved', 'quarantined'));
ALTER TABLE idea DROP CONSTRAINT idea_status_check;
ALTER TABLE idea ADD CONSTRAINT idea_status_check CHECK (status IN
    ('active', 'duplicate', 'archived', 'quarantined'));

-- Factory proposals about projects; a person accepts or dismisses them.
CREATE TABLE project_proposal (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    kind        text NOT NULL CHECK (kind IN ('new_project', 'add_to_project', 'related_projects')),
    collection_id uuid REFERENCES collection(id),
    related_collection_id uuid REFERENCES collection(id),
    title       text NOT NULL,
    rationale   text NOT NULL,
    members     jsonb NOT NULL DEFAULT '[]',   -- [{kind, id}]
    signature   text NOT NULL,                 -- dedupe key
    status      text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'accepted', 'dismissed')),
    decided_by  text,
    decided_at  timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_id, signature)
);

-- Grants and row-level security -----------------------------------------------------
GRANT SELECT, INSERT, UPDATE ON creative_profile, brand_source, name_screening, creative_area, exclusion_suggestion,
    generation_preset, generation_run, generation_output, area_assignment,
    exclusion_violation, project_proposal TO factory_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON area_rule TO factory_app;
GRANT DELETE ON collection_member, generation_preset TO factory_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO factory_app;
REVOKE DELETE, UPDATE ON creative_profile FROM factory_app;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['creative_profile', 'brand_source', 'name_screening', 'creative_area', 'area_rule',
                             'exclusion_suggestion', 'generation_preset', 'generation_run',
                             'generation_output', 'area_assignment', 'exclusion_violation',
                             'project_proposal']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR SELECT TO factory_app '
                       'USING (app_can_read(business_id, %L))', t || '_read', t, 'catalog');
        EXECUTE format('CREATE POLICY %I ON %I FOR INSERT TO factory_app '
                       'WITH CHECK (business_id = app_current_business())', t || '_insert', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR UPDATE TO factory_app '
                       'USING (business_id = app_current_business()) '
                       'WITH CHECK (business_id = app_current_business())', t || '_update', t);
    END LOOP;
END $$;
CREATE POLICY area_rule_delete ON area_rule FOR DELETE TO factory_app
    USING (business_id = app_current_business());
CREATE POLICY generation_preset_delete ON generation_preset FOR DELETE TO factory_app
    USING (business_id = app_current_business());
CREATE POLICY collection_member_delete ON collection_member FOR DELETE TO factory_app
    USING (business_id = app_current_business());
