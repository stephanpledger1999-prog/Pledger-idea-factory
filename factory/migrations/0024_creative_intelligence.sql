-- Creative Intelligence Engine (ADR 0030).
--
-- creative_concept: every text concept the engine writes before rendering, with the
--   strategy and niche angle it used, its fingerprint, the critic's review, the selection
--   decision and (once rendered) the artwork it became. Concepts are cheap; keeping them
--   lets the factory measure diversity, learn which strategies work, and render later.
-- creative_niche: niche maps (angles a niche can be explored from), curated or written by
--   the reasoning model, reused across runs.
-- creative_strategy: creative strategies the model proposed. Built-in strategies live in
--   code; a proposed one is used only after a person activates it.
-- artwork_evaluation gains 'visual_quality' (vision review of the image) and 'technical'
--   (measured file checks), kept apart from each other and from the older kinds.

CREATE TABLE creative_concept (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id   uuid NOT NULL REFERENCES business(id),
    run_id        uuid REFERENCES generation_run(id),
    batch_key     text NOT NULL,
    ref           integer NOT NULL CHECK (ref BETWEEN 0 AND 99),
    output_type   text NOT NULL,
    intent        text NOT NULL,
    quality_mode  text NOT NULL,
    title         text NOT NULL,
    strategy      text NOT NULL,
    niche         text NOT NULL DEFAULT '',
    angle         text NOT NULL DEFAULT '',
    concept       jsonb NOT NULL,
    fingerprint   jsonb NOT NULL,
    review        jsonb,
    score         numeric(5, 3),
    selected      boolean NOT NULL DEFAULT false,
    selection     jsonb,
    artwork_id    uuid REFERENCES artwork(id),
    version       text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (batch_key, ref)
);
CREATE INDEX creative_concept_business_idx ON creative_concept (business_id, created_at);
CREATE INDEX creative_concept_niche_idx ON creative_concept (business_id, niche, angle);
CREATE INDEX creative_concept_artwork_idx ON creative_concept (artwork_id);

CREATE TABLE creative_niche (
    business_id  uuid NOT NULL REFERENCES business(id),
    key          text NOT NULL CHECK (key ~ '^[a-z0-9_]{1,80}$'),
    label        text NOT NULL,
    angles       jsonb NOT NULL,
    source       text NOT NULL CHECK (source IN ('curated', 'model', 'person')),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, key)
);

CREATE TABLE creative_strategy (
    business_id  uuid NOT NULL REFERENCES business(id),
    name         text NOT NULL CHECK (name ~ '^[a-z][a-z0-9_]{2,40}$'),
    label        text NOT NULL,
    method       text NOT NULL,
    status       text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'active', 'retired')),
    proposed_by  text NOT NULL,
    decided_by   text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, name)
);

-- Creative DNA: what a person liked or disliked about one aspect of a piece. The value is
-- a snapshot of that aspect (the style, the slogan, the palette...) so the profile does not
-- change when the artwork is edited later. Personal taste, never evidence of demand.
CREATE TABLE creative_feedback (
    id          bigserial PRIMARY KEY,
    business_id uuid NOT NULL REFERENCES business(id),
    artwork_id  uuid NOT NULL REFERENCES artwork(id),
    actor       text NOT NULL,
    aspect      text NOT NULL CHECK (aspect IN ('style', 'subject', 'composition', 'typography',
                    'slogan', 'palette', 'meaning', 'emotional_impact', 'product_suitability',
                    'brand_potential')),
    verdict     text NOT NULL CHECK (verdict IN ('like', 'dislike')),
    value       text NOT NULL,
    note        text NOT NULL DEFAULT '',
    brand_id    uuid REFERENCES brand(id),
    project_id  uuid REFERENCES collection(id),
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX creative_feedback_actor_idx ON creative_feedback (business_id, actor, created_at);
CREATE INDEX creative_feedback_artwork_idx ON creative_feedback (artwork_id);

-- Benchmark: the old art prompts against the engine on identical briefs (ADR 0030).
CREATE TABLE creative_benchmark (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id uuid NOT NULL REFERENCES business(id),
    name        text NOT NULL,
    categories  jsonb NOT NULL,
    per_arm     integer NOT NULL CHECK (per_arm BETWEEN 1 AND 8),
    engine_mode text NOT NULL,
    status      text NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'running', 'partial', 'done')),
    created_by  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);
CREATE TABLE creative_benchmark_item (
    benchmark_id uuid NOT NULL REFERENCES creative_benchmark(id),
    business_id  uuid NOT NULL REFERENCES business(id),
    category     text NOT NULL,
    arm          text NOT NULL CHECK (arm IN ('baseline', 'engine')),
    artwork_id   uuid NOT NULL REFERENCES artwork(id),
    calls        numeric(6, 2) NOT NULL DEFAULT 0,  -- generation calls, shared over the batch
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (benchmark_id, artwork_id)
);
-- Every generation attempt of an arm, with its calls, including attempts that produced
-- nothing usable: the cost comparison must count failed work too.
CREATE TABLE creative_benchmark_attempt (
    id           bigserial PRIMARY KEY,
    benchmark_id uuid NOT NULL REFERENCES creative_benchmark(id),
    business_id  uuid NOT NULL REFERENCES business(id),
    category     text NOT NULL,
    arm          text NOT NULL CHECK (arm IN ('baseline', 'engine')),
    calls        integer NOT NULL DEFAULT 0 CHECK (calls >= 0),
    made         integer NOT NULL DEFAULT 0 CHECK (made >= 0),
    status       text NOT NULL DEFAULT '',
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX creative_benchmark_attempt_idx ON creative_benchmark_attempt (benchmark_id);
-- Blind pairwise votes: one baseline and one engine piece of the same category, sides
-- shuffled; the arm is never shown before the vote.
CREATE TABLE creative_benchmark_vote (
    id           bigserial PRIMARY KEY,
    benchmark_id uuid NOT NULL REFERENCES creative_benchmark(id),
    business_id  uuid NOT NULL REFERENCES business(id),
    baseline_id  uuid NOT NULL REFERENCES artwork(id),
    engine_id    uuid NOT NULL REFERENCES artwork(id),
    winner       text NOT NULL CHECK (winner IN ('baseline', 'engine', 'tie')),
    actor        text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (benchmark_id, baseline_id, engine_id, actor)
);

ALTER TABLE artwork_evaluation DROP CONSTRAINT artwork_evaluation_kind_check;
ALTER TABLE artwork_evaluation ADD CONSTRAINT artwork_evaluation_kind_check
    CHECK (kind IN ('artistic', 'commercial', 'visual_quality', 'technical'));

GRANT SELECT, INSERT, UPDATE ON creative_concept, creative_niche, creative_strategy TO factory_app;
GRANT SELECT, INSERT, DELETE ON creative_feedback TO factory_app;
GRANT SELECT, INSERT, UPDATE ON creative_benchmark, creative_benchmark_item, creative_benchmark_vote,
    creative_benchmark_attempt TO factory_app;
GRANT USAGE, SELECT ON SEQUENCE creative_benchmark_attempt_id_seq TO factory_app;
GRANT USAGE, SELECT ON SEQUENCE creative_benchmark_vote_id_seq TO factory_app;
GRANT USAGE, SELECT ON SEQUENCE creative_feedback_id_seq TO factory_app;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['creative_concept', 'creative_niche', 'creative_strategy',
                             'creative_benchmark', 'creative_benchmark_item',
                             'creative_benchmark_vote', 'creative_benchmark_attempt']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR SELECT TO factory_app '
                       'USING (app_can_read(business_id, %L))', t || '_read', t, 'design_assets');
        EXECUTE format('CREATE POLICY %I ON %I FOR INSERT TO factory_app '
                       'WITH CHECK (business_id = app_current_business())', t || '_insert', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR UPDATE TO factory_app '
                       'USING (business_id = app_current_business()) '
                       'WITH CHECK (business_id = app_current_business())', t || '_update', t);
    END LOOP;
END $$;
ALTER TABLE creative_feedback ENABLE ROW LEVEL SECURITY;
CREATE POLICY creative_feedback_read ON creative_feedback FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'design_assets'));
CREATE POLICY creative_feedback_insert ON creative_feedback FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
CREATE POLICY creative_feedback_delete ON creative_feedback FOR DELETE TO factory_app
    USING (business_id = app_current_business());

-- Design-led merchandise ideas (product concepts are no longer inventions by default).
INSERT INTO facet_value (facet, value) VALUES ('strategy', 'design_product')
    ON CONFLICT DO NOTHING;
