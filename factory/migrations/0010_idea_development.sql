-- 0010: development packets for qualified ideas (layer qualified -> developed).
-- A packet is the model's working plan for an idea. Costs are estimates and prices are
-- speculation, labelled as such; capabilities name a class and assume no equipment owned.

CREATE TABLE idea_development (
    id             bigserial PRIMARY KEY,
    idea_id        uuid NOT NULL,
    business_id    uuid NOT NULL,
    version        integer NOT NULL CHECK (version >= 1),
    packet         jsonb NOT NULL,
    prompt_version text NOT NULL,
    operation_id   uuid REFERENCES external_operation(id),
    created_at     timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id),
    UNIQUE (idea_id, version)
);
CREATE INDEX idea_development_business_idx ON idea_development (business_id, created_at DESC);

GRANT SELECT, INSERT ON idea_development TO factory_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO factory_app;
ALTER TABLE idea_development ENABLE ROW LEVEL SECURITY;
CREATE POLICY idea_development_read ON idea_development FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'ideas'));
CREATE POLICY idea_development_insert ON idea_development FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
