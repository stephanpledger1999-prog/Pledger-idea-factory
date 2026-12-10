-- 0011: artwork colorways (versions of one master for different garments and inks) and a
-- topic library for themed art (for example gym apparel), with usage counts so the factory
-- keeps moving to topics it has not used.

ALTER TABLE artwork DROP CONSTRAINT artwork_relation_to_parent_check;
ALTER TABLE artwork ADD CONSTRAINT artwork_relation_to_parent_check
    CHECK (relation_to_parent IN ('revision', 'variation', 'combination', 'colorway'));

CREATE TABLE art_topic (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id  uuid NOT NULL REFERENCES business(id),
    niche        text NOT NULL,          -- e.g. gym_apparel
    name         text NOT NULL,
    category     text NOT NULL,
    spec         jsonb NOT NULL,         -- motifs, why it resonates, IP, original route
    ip_basis     text NOT NULL CHECK (ip_basis IN ('original', 'fan_art', 'public_domain',
                                                   'reference_inspired')),
    resonance    smallint NOT NULL CHECK (resonance BETWEEN 1 AND 5),  -- model judgement
    used_count   integer NOT NULL DEFAULT 0,
    last_used_at timestamptz,
    status       text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'retired')),
    operation_id uuid REFERENCES external_operation(id),
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (business_id, niche, name)
);
CREATE INDEX art_topic_pick_idx ON art_topic (business_id, niche, status, used_count);

GRANT SELECT, INSERT, UPDATE ON art_topic TO factory_app;
ALTER TABLE art_topic ENABLE ROW LEVEL SECURITY;
CREATE POLICY art_topic_read ON art_topic FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'design_assets'));
CREATE POLICY art_topic_write ON art_topic FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
CREATE POLICY art_topic_update ON art_topic FOR UPDATE TO factory_app
    USING (business_id = app_current_business())
    WITH CHECK (business_id = app_current_business());
