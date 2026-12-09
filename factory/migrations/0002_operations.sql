-- 0002: control state, budgets, external operations, usage gate, execution routing (ADR 0006, 0007, 0016)

CREATE TABLE control_state (
    environment environment_name PRIMARY KEY,
    mode        text NOT NULL DEFAULT 'running'
                CHECK (mode IN ('running', 'paused', 'stopped', 'emergency')),
    epoch       bigint NOT NULL DEFAULT 0,
    changed_by  text NOT NULL DEFAULT 'system',
    reason      text NOT NULL DEFAULT 'initial',
    changed_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE control_event (
    id                bigserial PRIMARY KEY,
    environment       environment_name NOT NULL,
    from_mode         text NOT NULL,
    to_mode           text NOT NULL,
    epoch             bigint NOT NULL,
    actor             text NOT NULL,
    reason            text NOT NULL,
    armed_at_commit   uuid[] NOT NULL DEFAULT '{}',  -- stop report: operations already armed
    at                timestamptz NOT NULL DEFAULT now()
);

-- Spending categories (ADR 0016, section 5).
CREATE TABLE spending_category (
    name             text PRIMARY KEY,
    counts_toward_ceiling boolean NOT NULL,
    description      text NOT NULL
);
INSERT INTO spending_category VALUES
    ('subscription_fixed', false, 'Plan fees such as the Claude subscription; reported, outside the ceiling'),
    ('subscription_usage', false, 'Usage of subscription allowances; limited by the usage gate, not money'),
    ('metered_api', true, 'Language-model and other metered APIs'),
    ('image_generation', true, 'Image generation and editing providers'),
    ('infrastructure', true, 'Database, hosting, storage, backups'),
    ('development', true, 'Development-environment provider spend (separate budget)');

CREATE TABLE budget (
    id           bigserial PRIMARY KEY,
    environment  environment_name NOT NULL,
    scope_kind   text NOT NULL,   -- global_month, global_day, layer, category, workflow_run, mission, brand…
    scope_key    text NOT NULL,
    category     text REFERENCES spending_category(name),  -- null: applies to every money category
    period_start timestamptz,
    period_end   timestamptz,
    limit_usd    numeric(14, 6) NOT NULL CHECK (limit_usd >= 0),
    reserved_usd numeric(14, 6) NOT NULL DEFAULT 0 CHECK (reserved_usd >= 0),
    settled_usd  numeric(14, 6) NOT NULL DEFAULT 0 CHECK (settled_usd >= 0),
    -- Settled actuals above the reservation are recorded here instead of blocking settlement.
    overrun_usd  numeric(14, 6) NOT NULL DEFAULT 0 CHECK (overrun_usd >= 0),
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (environment, scope_kind, scope_key, period_start)
);

CREATE TABLE external_operation (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    environment      environment_name NOT NULL,
    backend          text NOT NULL,
    category         text NOT NULL REFERENCES spending_category(name),
    workflow         text NOT NULL,
    state            text NOT NULL
                     CHECK (state IN ('reserved', 'armed', 'succeeded', 'failed', 'uncertain', 'cancelled')),
    reservation_usd  numeric(14, 6) NOT NULL CHECK (reservation_usd >= 0),
    actual_usd       numeric(14, 6) CHECK (actual_usd >= 0),
    epoch_at_reserve bigint NOT NULL,
    idempotency_key  text NOT NULL,
    provider_job_id  text,
    attempt          integer NOT NULL DEFAULT 1,
    retry_of         uuid REFERENCES external_operation(id),
    detail           text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    armed_at         timestamptz,
    finished_at      timestamptz,
    UNIQUE (environment, idempotency_key)
);
CREATE INDEX external_operation_state_idx ON external_operation (environment, state, created_at);

CREATE TABLE operation_budget (
    operation_id uuid NOT NULL REFERENCES external_operation(id),
    budget_id    bigint NOT NULL REFERENCES budget(id),
    PRIMARY KEY (operation_id, budget_id)
);

-- Which execution backends Stephan has authorized (ADR 0016). Paid backends default to not authorized.
CREATE TABLE backend_authorization (
    environment   environment_name NOT NULL,
    backend       text NOT NULL,
    billing_class text NOT NULL REFERENCES spending_category(name),
    authorized    boolean NOT NULL DEFAULT false,
    enabled       boolean NOT NULL DEFAULT false,
    authorized_by text,
    authorized_at timestamptz,
    note          text,
    PRIMARY KEY (environment, backend),
    CHECK (NOT authorized OR authorized_by IS NOT NULL)
);

CREATE TABLE execution_route (
    environment              environment_name NOT NULL,
    workflow                 text NOT NULL,
    primary_backend          text NOT NULL,
    model                    text NOT NULL,
    effort                   text CHECK (effort IN ('low', 'medium', 'high', 'xhigh', 'max')),
    fallbacks                jsonb NOT NULL DEFAULT '[]'::jsonb,  -- [{"backend", "model", "effort"}]
    allow_automatic_fallback boolean NOT NULL DEFAULT false,      -- across billing classes
    max_concurrency          integer NOT NULL DEFAULT 1 CHECK (max_concurrency > 0),
    timeout_s                integer NOT NULL DEFAULT 300 CHECK (timeout_s > 0),
    updated_by               text NOT NULL,
    updated_at               timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (environment, workflow)
);

-- Shared usage gate per backend (ADR 0016, section 3; acceptance E-11).
CREATE TABLE usage_gate (
    environment environment_name NOT NULL,
    backend     text NOT NULL,
    state       text NOT NULL DEFAULT 'open'
                CHECK (state IN ('open', 'suspended_until', 'suspended_manual')),
    until       timestamptz,
    reason      text NOT NULL DEFAULT 'open',
    backoff_level integer NOT NULL DEFAULT 0,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (environment, backend),
    CHECK ((state = 'suspended_until') = (until IS NOT NULL))
);

CREATE TABLE usage_gate_event (
    id          bigserial PRIMARY KEY,
    environment environment_name NOT NULL,
    backend     text NOT NULL,
    state       text NOT NULL,
    until       timestamptz,
    reason      text NOT NULL,
    window_utilization jsonb NOT NULL DEFAULT '{}'::jsonb,
    at          timestamptz NOT NULL DEFAULT now()
);
