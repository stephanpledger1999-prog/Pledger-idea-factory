-- 0001: workspace, legal entities, businesses, brands, sharing grants, audit, settings (ADR 0015, 0011)
-- Standard PostgreSQL only (ADR 0003).

CREATE TYPE environment_name AS ENUM ('development', 'production');

CREATE TABLE workspace (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name        text NOT NULL,
    environment environment_name NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- Recorded only; the factory never registers or creates legal entities (ADR 0014).
CREATE TABLE legal_entity (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id uuid NOT NULL REFERENCES workspace(id),
    name         text NOT NULL,
    entity_kind  text NOT NULL DEFAULT 'unspecified',
    notes        text,
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE business (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id),
    legal_entity_id uuid REFERENCES legal_entity(id),
    name            text NOT NULL,
    kind            text NOT NULL CHECK (kind IN ('operating', 'incubator')),
    status          text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'dormant', 'closed')),
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, name)
);

-- Minimal brand record; the brand engine (BR track) adds identity, collections, lifecycle detail.
CREATE TABLE brand (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    uuid NOT NULL REFERENCES workspace(id),
    business_id     uuid NOT NULL REFERENCES business(id),
    name            text NOT NULL,
    lifecycle_stage text NOT NULL DEFAULT 'discovered',
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX brand_business_idx ON brand (business_id);

-- A brand move is a recorded event; child records reference brand_id, never a copied business_id.
CREATE TABLE brand_move (
    id               bigserial PRIMARY KEY,
    brand_id         uuid NOT NULL REFERENCES brand(id),
    from_business_id uuid NOT NULL REFERENCES business(id),
    to_business_id   uuid NOT NULL REFERENCES business(id),
    moved_by         text NOT NULL,
    reason           text NOT NULL,
    moved_at         timestamptz NOT NULL DEFAULT now(),
    CHECK (from_business_id <> to_business_id)
);

-- Data categories that sharing grants can name.
CREATE TABLE data_category (
    name        text PRIMARY KEY,
    description text NOT NULL
);
INSERT INTO data_category (name, description) VALUES
    ('brands', 'Brand records and their strategy'),
    ('research', 'Research findings and mission results'),
    ('supplier_records', 'Supplier and partner records'),
    ('design_assets', 'Visual concepts and design files'),
    ('performance_data', 'Sales and performance data'),
    ('capabilities', 'Equipment, processes and materials registry'),
    ('catalog', 'Products and collections');

CREATE TABLE sharing_grant (
    id                 bigserial PRIMARY KEY,
    source_business_id uuid NOT NULL REFERENCES business(id),
    target_business_id uuid NOT NULL REFERENCES business(id),
    categories         text[] NOT NULL CHECK (cardinality(categories) > 0),
    authorized_by      text NOT NULL,
    reason             text NOT NULL,
    created_at         timestamptz NOT NULL DEFAULT now(),
    revoked_at         timestamptz,
    revoked_by         text,
    CHECK (source_business_id <> target_business_id)
);

-- Every category in a grant must exist.
CREATE FUNCTION sharing_grant_check_categories() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM unnest(NEW.categories) c WHERE c NOT IN (SELECT name FROM data_category)
    ) THEN
        RAISE EXCEPTION 'unknown data category in sharing grant: %', NEW.categories;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER sharing_grant_categories BEFORE INSERT OR UPDATE ON sharing_grant
    FOR EACH ROW EXECUTE FUNCTION sharing_grant_check_categories();

CREATE TABLE audit_log (
    id          bigserial PRIMARY KEY,
    at          timestamptz NOT NULL DEFAULT now(),
    environment environment_name NOT NULL,
    actor       text NOT NULL,
    action      text NOT NULL,
    subject     text,
    details     jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX audit_log_at_idx ON audit_log (at);

-- Configuration values (budgets, capacities, schedules, routing defaults…), versioned via audit_log.
CREATE TABLE setting (
    environment environment_name NOT NULL,
    key         text NOT NULL,
    value       jsonb NOT NULL,
    updated_by  text NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (environment, key)
);
