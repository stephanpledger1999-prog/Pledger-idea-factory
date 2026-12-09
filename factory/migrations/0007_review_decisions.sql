-- Human review decisions made in the command center (M3 app).
--
-- A decision is a person's judgement about one idea in the human-review layer. It is not
-- proof of demand (human approval is a separate signal from sales) and it is not a
-- production authorization: production needs its own named authorization (ADR 0008,
-- ADR 0012), which is built in a later phase.

CREATE TABLE review_decision (
    id          bigserial PRIMARY KEY,
    idea_id     uuid NOT NULL,
    business_id uuid NOT NULL,
    decision    text NOT NULL CHECK (decision IN ('approve', 'decline', 'return')),
    note        text NOT NULL DEFAULT '',
    actor       text NOT NULL CHECK (length(btrim(actor)) > 0),
    created_at  timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (idea_id, business_id) REFERENCES idea(id, business_id),
    CHECK (decision = 'approve' OR length(btrim(note)) > 0)
);
CREATE INDEX review_decision_idea_idx ON review_decision (idea_id, created_at DESC);
CREATE TRIGGER review_decision_append_only BEFORE UPDATE OR DELETE ON review_decision
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

GRANT SELECT, INSERT ON review_decision TO factory_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO factory_app;
ALTER TABLE review_decision ENABLE ROW LEVEL SECURITY;
CREATE POLICY review_decision_read ON review_decision FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'ideas'));
CREATE POLICY review_decision_insert ON review_decision FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
