-- 0009: rubric scores for ideas, used by automatic qualification (raw -> qualified).
-- A score is a model's judgement, labelled as such; it is not evidence of demand.

CREATE TABLE idea_score (
    id             bigserial PRIMARY KEY,
    idea_id        uuid NOT NULL,
    business_id    uuid NOT NULL,
    rubric_version text NOT NULL,
    scores         jsonb NOT NULL,
    overall        numeric(4, 2) NOT NULL,
    rationale      text NOT NULL,
    scorer         text NOT NULL,
    operation_id   uuid REFERENCES external_operation(id),
    created_at     timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id),
    UNIQUE (idea_id, rubric_version)
);
CREATE INDEX idea_score_overall_idx ON idea_score (business_id, rubric_version, overall DESC);

GRANT SELECT, INSERT ON idea_score TO factory_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO factory_app;
ALTER TABLE idea_score ENABLE ROW LEVEL SECURITY;
CREATE POLICY idea_score_read ON idea_score FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'ideas'));
CREATE POLICY idea_score_insert ON idea_score FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
