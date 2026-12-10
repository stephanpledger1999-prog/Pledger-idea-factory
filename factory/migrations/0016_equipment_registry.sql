-- 0014: Equipment and Manufacturing Registry, equipment-driven generation (ADR 0021).
--
-- Equipment categories and equipment types are creative areas (kinds 'equipment_category'
-- and 'equipment_type' under the root area 'equipment'), so the existing inclusion and
-- exclusion rules (global, brand, mode, project, preset, run), their precedence, the
-- descendant inheritance and the person guard apply to equipment unchanged. Individual
-- machine models, manufacturers, materials, processes, compatibility rules, My Equipment,
-- manufacturing plans and the equipment relationships are new tables here.
--
-- Nothing here marks any machine as owned: a registry entry is knowledge, not inventory.
-- Only a person can put equipment in My Equipment as current (owned and verified).

ALTER TABLE creative_area DROP CONSTRAINT creative_area_kind_check;
ALTER TABLE creative_area ADD CONSTRAINT creative_area_kind_check CHECK (kind IN (
    'category', 'area', 'style', 'subject', 'product_type', 'material', 'process',
    'franchise', 'industry', 'audience', 'keyword', 'equipment_category', 'equipment_type'));

-- Evidence levels used everywhere a fact about equipment is stored.
--   verified     a person checked it against an authoritative source (name and date kept)
--   sourced      taken from a cited manufacturer or retailer page, not yet checked by a person
--   estimate     a number worked out from other facts (basis kept)
--   assumption   stated without evidence
--   ai_generated drafted by a model from its own knowledge
--   unknown      nobody knows yet
CREATE FUNCTION equipment_evidence_ok(e text) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
    SELECT e IN ('verified', 'sourced', 'estimate', 'assumption', 'ai_generated', 'unknown')
$$;

-- Manufacturing processes (laser engraving, DTF transfer, embroidery, ...). `art` holds the
-- design constraints equipment-aware artwork follows for this process.
CREATE TABLE manufacturing_process (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    slug        text NOT NULL CHECK (slug ~ '^[a-z0-9][a-z0-9_]{0,79}$'),
    name        text NOT NULL,
    category_slug text NOT NULL,              -- equipment category area it belongs to
    description text NOT NULL DEFAULT '',
    art         jsonb NOT NULL DEFAULT '{}',  -- artwork constraints for this process
    food_safe   text NOT NULL DEFAULT 'unknown' CHECK (food_safe IN ('no', 'conditional',
                                                                     'unknown')),
    origin      text NOT NULL CHECK (origin IN ('seed', 'custom', 'discovered')),
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_id, slug)
);

CREATE TABLE material (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    slug        text NOT NULL CHECK (slug ~ '^[a-z0-9][a-z0-9_]{0,79}$'),
    name        text NOT NULL,
    family      text NOT NULL,
    synonyms    text[] NOT NULL DEFAULT '{}',
    hazards     text NOT NULL DEFAULT '',
    origin      text NOT NULL CHECK (origin IN ('seed', 'custom', 'discovered')),
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_id, slug)
);

-- Deterministic material rules for a process or an equipment type. `prohibited` means unsafe
-- (toxic gas, fire, reflected beam, food contact): no production authorization can use it,
-- whatever any model says. `incompatible` means it does not work. Only a person changes or
-- removes a prohibited rule.
CREATE TABLE material_rule (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    process_slug text,
    equipment_type_slug text,
    material_slug text NOT NULL,
    verdict     text NOT NULL CHECK (verdict IN ('compatible', 'conditional', 'incompatible',
                                                 'prohibited')),
    reason      text NOT NULL,
    conditions  text NOT NULL DEFAULT '',
    evidence    text NOT NULL CHECK (equipment_evidence_ok(evidence)),
    source_url  text,
    source_title text,
    verified_by text,
    verified_at timestamptz,
    origin      text NOT NULL CHECK (origin IN ('seed', 'custom', 'research')),
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(process_slug, equipment_type_slug) >= 1),
    CHECK (evidence <> 'verified' OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)),
    CHECK (evidence <> 'sourced' OR source_url IS NOT NULL)
);
CREATE UNIQUE INDEX material_rule_uniq ON material_rule (business_id,
    coalesce(process_slug, ''), coalesce(equipment_type_slug, ''), material_slug);

CREATE FUNCTION material_rule_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    person text := coalesce(current_setting('app.person', true), '');
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.evidence = 'verified' AND person = '' THEN
            RAISE EXCEPTION 'only a person can mark a material rule verified';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.verdict = 'prohibited' AND person = '' THEN
        RAISE EXCEPTION 'a prohibited material rule can only be changed by a person';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.evidence = 'verified' AND OLD.evidence <> 'verified'
       AND person = '' THEN
        RAISE EXCEPTION 'only a person can mark a material rule verified';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER material_rule_guard BEFORE INSERT OR UPDATE OR DELETE ON material_rule
    FOR EACH ROW EXECUTE FUNCTION material_rule_guard();

-- Individual machine models. Every specification is stored with its evidence level and
-- source: specs = {"field": {"value": ..., "evidence": ..., "source": url, "note": ...}}.
-- Two machines of the same type never share a profile.
CREATE TABLE equipment_model (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id  uuid NOT NULL REFERENCES business(id),
    type_area_id uuid NOT NULL REFERENCES creative_area(id),
    manufacturer text NOT NULL CHECK (length(btrim(manufacturer)) BETWEEN 1 AND 80),
    model        text NOT NULL CHECK (length(btrim(model)) BETWEEN 1 AND 120),
    variant      text NOT NULL DEFAULT '',
    summary      text NOT NULL DEFAULT '',
    processes    text[] NOT NULL DEFAULT '{}',
    specs        jsonb NOT NULL DEFAULT '{}',
    documentation jsonb NOT NULL DEFAULT '[]',   -- [{title, url, kind}]
    status       text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'proposed',
                                                                  'retired')),
    origin       text NOT NULL CHECK (origin IN ('seed', 'custom', 'research')),
    created_by   text NOT NULL,
    updated_by   text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX equipment_model_uniq ON equipment_model
    (business_id, lower(manufacturer), lower(model), lower(variant));
CREATE INDEX equipment_model_type_idx ON equipment_model (type_area_id);

-- A spec marked verified names who verified it; only a person can do that.
CREATE FUNCTION equipment_model_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    person text := coalesce(current_setting('app.person', true), '');
    f text;
BEGIN
    FOR f IN SELECT jsonb_object_keys(NEW.specs) LOOP
        IF NOT equipment_evidence_ok(NEW.specs -> f ->> 'evidence') THEN
            RAISE EXCEPTION 'specification % has no valid evidence level', f;
        END IF;
        IF NEW.specs -> f ->> 'evidence' = 'verified' AND (
               TG_OP = 'INSERT' OR OLD.specs -> f ->> 'evidence' IS DISTINCT FROM 'verified'
               OR OLD.specs -> f -> 'value' IS DISTINCT FROM NEW.specs -> f -> 'value') THEN
            IF person = '' OR coalesce(NEW.specs -> f ->> 'verified_by', '') = '' THEN
                RAISE EXCEPTION 'only a person can mark specification % verified', f;
            END IF;
        END IF;
    END LOOP;
    RETURN NEW;
END $$;
CREATE TRIGGER equipment_model_guard BEFORE INSERT OR UPDATE ON equipment_model
    FOR EACH ROW EXECUTE FUNCTION equipment_model_guard();

-- Every change to a model's profile, append-only.
CREATE TABLE equipment_spec_change (
    id          bigserial PRIMARY KEY,
    business_id uuid NOT NULL REFERENCES business(id),
    model_id    uuid NOT NULL REFERENCES equipment_model(id),
    field       text NOT NULL,
    old_value   jsonb,
    new_value   jsonb,
    changed_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER equipment_spec_change_append_only BEFORE UPDATE OR DELETE ON equipment_spec_change
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

-- Processes that work well one after the other or together (laser then UV print, DTF plus
-- embroidery, ...). Used by combined exploration and the opportunity report.
CREATE TABLE equipment_relation (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    from_process text NOT NULL,
    to_process  text NOT NULL,
    kind        text NOT NULL CHECK (kind IN ('sequence', 'complement')),
    note        text NOT NULL,
    evidence    text NOT NULL DEFAULT 'ai_generated' CHECK (equipment_evidence_ok(evidence)),
    origin      text NOT NULL CHECK (origin IN ('seed', 'custom', 'research')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_id, from_process, to_process, kind)
);

-- My Equipment: what the business owns, plans to buy, may use later, or has a partner for.
-- 'current' needs a person's verification (name and date): registering a model in the
-- library never makes it owned. Outsourced capacity can only be used for production with a
-- verified, unexpired supplier record (ADR 0008).
CREATE TABLE equipment_inventory (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id  uuid NOT NULL REFERENCES business(id),
    model_id     uuid REFERENCES equipment_model(id),
    type_area_id uuid NOT NULL REFERENCES creative_area(id),
    label        text NOT NULL CHECK (length(btrim(label)) BETWEEN 2 AND 120),
    capability_class text NOT NULL CHECK (capability_class IN ('current', 'planned',
                                          'future_experimental', 'outsourced')),
    verified_by  text,
    verified_at  timestamptz,
    supplier     text,
    supplier_verified_by text,
    supplier_verified_at timestamptz,
    supplier_expires_at timestamptz,
    purchase_price numeric(12, 2),
    price_evidence text CHECK (price_evidence IS NULL OR equipment_evidence_ok(price_evidence)),
    acquired_on  date,
    quantity     integer NOT NULL DEFAULT 1 CHECK (quantity BETWEEN 1 AND 1000),
    notes        text NOT NULL DEFAULT '',
    status       text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'retired')),
    created_by   text NOT NULL,
    updated_by   text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    CHECK (capability_class <> 'current' OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)),
    CHECK (capability_class <> 'outsourced' OR supplier IS NOT NULL)
);
CREATE INDEX equipment_inventory_model_idx ON equipment_inventory (model_id);

CREATE FUNCTION equipment_inventory_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    person text := coalesce(current_setting('app.person', true), '');
BEGIN
    -- The factory can't give itself equipment: My Equipment is a person's record.
    IF person = '' THEN
        RAISE EXCEPTION 'only a person can change My Equipment';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER equipment_inventory_guard BEFORE INSERT OR UPDATE OR DELETE ON equipment_inventory
    FOR EACH ROW EXECUTE FUNCTION equipment_inventory_guard();

-- Machine- and manufacturer-level inclusion/exclusion rules (categories and types use
-- area_rule). Same scopes and the same person guard as area_rule.
CREATE TABLE equipment_rule (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    scope       text NOT NULL CHECK (scope IN ('global', 'project', 'mode', 'brand')),
    scope_ref   text NOT NULL DEFAULT '',
    effect      text NOT NULL CHECK (effect IN ('include', 'exclude')),
    model_id    uuid REFERENCES equipment_model(id),
    manufacturer text CHECK (manufacturer IS NULL OR length(btrim(manufacturer)) BETWEEN 1 AND 80),
    state       text NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'suspended')),
    note        text NOT NULL DEFAULT '',
    created_by  text NOT NULL,
    created_by_kind text NOT NULL CHECK (created_by_kind IN ('person', 'factory')),
    updated_by  text NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(model_id, manufacturer) = 1),
    CHECK ((scope = 'global') = (scope_ref = ''))
);
CREATE UNIQUE INDEX equipment_rule_uniq ON equipment_rule
    (business_id, scope, scope_ref, coalesce(model_id::text, lower(manufacturer)));
CREATE TRIGGER equipment_rule_person_guard BEFORE INSERT OR UPDATE OR DELETE ON equipment_rule
    FOR EACH ROW EXECUTE FUNCTION area_rule_person_guard();

-- Saved equipment combinations, reusable in any run, project or brand configuration.
CREATE TABLE equipment_preset (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    name        text NOT NULL CHECK (length(btrim(name)) BETWEEN 2 AND 80),
    description text NOT NULL DEFAULT '',
    selection   jsonb NOT NULL,
    created_by  text NOT NULL,
    updated_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_id, name)
);

-- Requests to research equipment the registry doesn't know yet. Results arrive as
-- 'proposed' models with every field marked ai_generated until a person reviews them.
CREATE TABLE equipment_research (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    query       text NOT NULL CHECK (length(btrim(query)) BETWEEN 3 AND 300),
    status      text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done',
                                                                'failed')),
    result      jsonb NOT NULL DEFAULT '{}',
    model_id    uuid REFERENCES equipment_model(id),
    requested_by text NOT NULL,
    operation_id uuid REFERENCES external_operation(id),
    created_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);

-- Manufacturing plan of an idea (append-only, versioned) and its deterministic check.
CREATE TABLE manufacturing_plan (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    idea_id     uuid NOT NULL,
    version     integer NOT NULL,
    run_id      uuid REFERENCES generation_run(id),
    strategy    text NOT NULL,
    plan        jsonb NOT NULL,        -- as drafted (a model's draft, an estimate)
    checks      jsonb NOT NULL,        -- the deterministic check, finding by finding
    status      text NOT NULL CHECK (status IN ('compatible_verified', 'compatible_unverified',
                                                'unknown', 'outside_selection', 'incompatible',
                                                'unsafe')),
    operation_id uuid REFERENCES external_operation(id),
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id),
    UNIQUE (idea_id, version)
);
CREATE TRIGGER manufacturing_plan_append_only BEFORE UPDATE OR DELETE ON manufacturing_plan
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

-- Relationships between equipment and everything else (first-class knowledge edges).
CREATE TABLE equipment_link (
    id           bigserial PRIMARY KEY,
    business_id  uuid NOT NULL REFERENCES business(id),
    model_id     uuid REFERENCES equipment_model(id),
    type_area_id uuid REFERENCES creative_area(id),
    idea_id      uuid,
    artwork_id   uuid REFERENCES artwork(id),
    brand_id     uuid REFERENCES brand(id),
    collection_id uuid REFERENCES collection(id),
    role         text NOT NULL CHECK (role IN ('primary', 'supporting', 'target_process')),
    requirement  text NOT NULL DEFAULT 'required' CHECK (requirement IN ('required', 'optional')),
    process_slug text,
    fit          text NOT NULL CHECK (fit IN ('verified', 'unverified', 'unknown',
                                              'outside_selection', 'incompatible', 'unsafe',
                                              'concept')),
    plan_id      uuid REFERENCES manufacturing_plan(id),
    run_id       uuid REFERENCES generation_run(id),
    created_at   timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(model_id, type_area_id) >= 1),
    CHECK (num_nonnulls(idea_id, artwork_id, brand_id, collection_id) = 1),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id)
);
CREATE INDEX equipment_link_model_idx ON equipment_link (model_id);
CREATE INDEX equipment_link_type_idx ON equipment_link (type_area_id);
CREATE INDEX equipment_link_idea_idx ON equipment_link (idea_id);
CREATE INDEX equipment_link_artwork_idx ON equipment_link (artwork_id);

-- How far an artwork is from production on a process: an artistic concept made for it,
-- an adapted file, or a manufacturing-ready file. Only a person marks a file ready, and
-- only when every technical check for the process is recorded as passed.
CREATE TABLE artwork_readiness (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    artwork_id  uuid NOT NULL REFERENCES artwork(id),
    process_slug text NOT NULL,
    model_id    uuid REFERENCES equipment_model(id),
    level       text NOT NULL CHECK (level IN ('concept', 'adapted', 'manufacturing_ready')),
    checks      jsonb NOT NULL DEFAULT '{}',   -- check name -> {"passed": bool, "note": ...}
    adaptation_id uuid REFERENCES product_adaptation(id),
    run_id      uuid REFERENCES generation_run(id),
    set_by      text NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX artwork_readiness_uniq ON artwork_readiness
    (artwork_id, process_slug, coalesce(model_id::text, ''));

CREATE FUNCTION artwork_readiness_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    person text := coalesce(current_setting('app.person', true), '');
    failed integer;
BEGIN
    IF NEW.level = 'manufacturing_ready' THEN
        IF person = '' THEN
            RAISE EXCEPTION 'only a person can mark artwork manufacturing-ready';
        END IF;
        IF jsonb_typeof(NEW.checks) <> 'object' THEN
            RAISE EXCEPTION 'checks must name each technical check and whether it passed';
        END IF;
        SELECT count(*) INTO failed FROM jsonb_each(NEW.checks) c
            WHERE coalesce((c.value ->> 'passed')::boolean, false) IS NOT TRUE;
        IF failed > 0 OR NEW.checks = '{}'::jsonb THEN
            RAISE EXCEPTION 'every technical check must pass before a file is manufacturing-ready';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER artwork_readiness_guard BEFORE INSERT OR UPDATE ON artwork_readiness
    FOR EACH ROW EXECUTE FUNCTION artwork_readiness_guard();

-- Production authorization: refused by the database unless a person authorizes and the
-- plan's deterministic check found nothing unsafe, incompatible or unverified.
CREATE TABLE production_authorization (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    idea_id     uuid NOT NULL,
    plan_id     uuid NOT NULL REFERENCES manufacturing_plan(id),
    authorized_by text NOT NULL,
    note        text NOT NULL DEFAULT '',
    created_at  timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id)
);
CREATE FUNCTION production_authorization_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    person text := coalesce(current_setting('app.person', true), '');
    st text;
BEGIN
    IF person = '' THEN
        RAISE EXCEPTION 'production is authorized by a person, never by the factory';
    END IF;
    SELECT status INTO st FROM manufacturing_plan WHERE id = NEW.plan_id AND idea_id = NEW.idea_id;
    IF st IS DISTINCT FROM 'compatible_verified' THEN
        RAISE EXCEPTION 'production refused: the manufacturing plan is % (it must be compatible_verified)',
            coalesce(st, 'missing');
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER production_authorization_guard BEFORE INSERT OR UPDATE ON production_authorization
    FOR EACH ROW EXECUTE FUNCTION production_authorization_guard();
CREATE TRIGGER production_authorization_append_only BEFORE DELETE ON production_authorization
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

-- Equipment findings are logged with the other checks.
ALTER TABLE exclusion_violation DROP CONSTRAINT exclusion_violation_stage_check;
ALTER TABLE exclusion_violation ADD CONSTRAINT exclusion_violation_stage_check
    CHECK (stage IN ('pre_generation', 'keyword', 'semantic', 'visual', 'equipment'));

-- Grants and row-level security -----------------------------------------------------
GRANT SELECT, INSERT, UPDATE ON manufacturing_process, material, material_rule, equipment_model,
    equipment_relation, equipment_inventory, equipment_preset, equipment_research,
    equipment_link, artwork_readiness TO factory_app;
GRANT SELECT, INSERT ON equipment_spec_change, manufacturing_plan, production_authorization
    TO factory_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON equipment_rule TO factory_app;
GRANT DELETE ON equipment_preset, equipment_inventory, material_rule, equipment_link
    TO factory_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO factory_app;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['manufacturing_process', 'material', 'material_rule',
                             'equipment_model', 'equipment_spec_change', 'equipment_relation',
                             'equipment_inventory', 'equipment_rule', 'equipment_preset',
                             'equipment_research', 'manufacturing_plan', 'equipment_link',
                             'artwork_readiness', 'production_authorization']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR SELECT TO factory_app '
                       'USING (app_can_read(business_id, %L))', t || '_read', t, 'capabilities');
        EXECUTE format('CREATE POLICY %I ON %I FOR INSERT TO factory_app '
                       'WITH CHECK (business_id = app_current_business())', t || '_insert', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR UPDATE TO factory_app '
                       'USING (business_id = app_current_business()) '
                       'WITH CHECK (business_id = app_current_business())', t || '_update', t);
    END LOOP;
END $$;
CREATE POLICY equipment_rule_delete ON equipment_rule FOR DELETE TO factory_app
    USING (business_id = app_current_business());
CREATE POLICY equipment_preset_delete ON equipment_preset FOR DELETE TO factory_app
    USING (business_id = app_current_business());
CREATE POLICY equipment_inventory_delete ON equipment_inventory FOR DELETE TO factory_app
    USING (business_id = app_current_business());
CREATE POLICY material_rule_delete ON material_rule FOR DELETE TO factory_app
    USING (business_id = app_current_business());
-- A recheck replaces the plan links of an idea.
CREATE POLICY equipment_link_delete ON equipment_link FOR DELETE TO factory_app
    USING (business_id = app_current_business());

-- Notifications (ADR 0022): a machine proposed by equipment research is new content in the
-- Equipment section. Seeded machines and ones a person adds announce nothing.
INSERT INTO notification_kind VALUES
    ('equipment_discovered', 'research', 'normal', 'equipment', 'New equipment proposed',
     '{n} new equipment proposals', true);

CREATE FUNCTION trg_notify_equipment() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    IF NEW.origin = 'research' THEN
        PERFORM notify_content(NEW.business_id, 'equipment_discovered', 'equipment', NEW.id,
                               btrim(NEW.manufacturer || ' ' || NEW.model || ' ' || NEW.variant),
                               NULL, NULL, NULL, NULL, 'research_equipment');
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER equipment_model_notify AFTER INSERT ON equipment_model
    FOR EACH ROW EXECUTE FUNCTION trg_notify_equipment();
