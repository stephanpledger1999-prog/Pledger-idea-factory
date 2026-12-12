-- Artistic intelligence (ADR 0032).
--
-- art_knowledge: what the studio knows about art and design, as principles that can be
--   reasoned with (why something works, how to use it, when breaking it works, how it
--   fails, what it looks like in an image), not as style keywords. Kinds cover principles,
--   composition, colour, typography, illustration, drawing, symbolism, storytelling,
--   movements, disciplines, contemporary and subcultural aesthetics, production-aware art
--   and pitfalls. Starting entries are curated from cited literature (origin 'seed'); people
--   add and edit entries; a model may only propose (status 'proposed') until a person
--   accepts. Nothing here is a design to copy: entries describe principles in words.
-- art_source / art_knowledge_citation: where an entry comes from (book, museum page, a
--   person, an observation), so every claim is traceable; url_checked_on is set only for
--   links someone actually opened.
-- art_knowledge_link: how entries relate (influenced by, reacts against, pairs with...).
-- creative_study: the understanding-and-research step of one concept batch (intent,
--   audience, culture, open questions with the assumption taken, chosen influences and
--   directions), so "why it works" can be explained from what was actually decided.
-- art_knowledge_use: which entries a study, concept, art direction, critique or fix used,
--   for explanations now and for learning what leads to work people keep.

CREATE TABLE art_source (
    business_id     uuid NOT NULL REFERENCES business(id),
    key             text NOT NULL CHECK (key ~ '^[a-z0-9_]{2,60}$'),
    title           text NOT NULL,
    author          text NOT NULL DEFAULT '',
    year            integer CHECK (year IS NULL OR year BETWEEN 1000 AND 2100),
    publisher       text NOT NULL DEFAULT '',
    kind            text NOT NULL CHECK (kind IN ('book', 'article', 'museum', 'reference',
                        'person', 'observation')),
    url             text,
    url_checked_on  date,
    origin          text NOT NULL CHECK (origin IN ('seed', 'person', 'research')),
    created_by      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, key)
);

CREATE TABLE art_knowledge (
    business_id     uuid NOT NULL REFERENCES business(id),
    key             text NOT NULL CHECK (key ~ '^[a-z][a-z0-9_]{1,60}$'),
    kind            text NOT NULL CHECK (kind IN ('principle', 'composition', 'color',
                        'typography', 'illustration', 'drawing', 'symbolism', 'storytelling',
                        'movement', 'discipline', 'aesthetic', 'production', 'pitfall')),
    name            text NOT NULL,
    summary         text NOT NULL,
    why_it_works    text NOT NULL DEFAULT '',
    how_to_use      text NOT NULL DEFAULT '',
    when_to_break   text NOT NULL DEFAULT '',
    failure_modes   text NOT NULL DEFAULT '',
    visual_signals  text[] NOT NULL DEFAULT '{}',
    vocabulary      text[] NOT NULL DEFAULT '{}',
    suits           text[] NOT NULL DEFAULT '{}',
    status          text NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'proposed', 'retired')),
    origin          text NOT NULL CHECK (origin IN ('seed', 'person', 'research', 'model')),
    -- The seed revision a 'seed' entry was written from; a newer seed may update the
    -- entry only while nobody has edited it (updated_by = 'seed').
    seed_version    integer,
    reviewed_by     text,
    reviewed_at     timestamptz,
    created_by      text NOT NULL,
    updated_by      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, key)
);
CREATE INDEX art_knowledge_kind_idx ON art_knowledge (business_id, kind, status);

CREATE TABLE art_knowledge_citation (
    business_id    uuid NOT NULL,
    knowledge_key  text NOT NULL,
    source_key     text NOT NULL,
    locator        text NOT NULL DEFAULT '',
    PRIMARY KEY (business_id, knowledge_key, source_key),
    FOREIGN KEY (business_id, knowledge_key) REFERENCES art_knowledge (business_id, key),
    FOREIGN KEY (business_id, source_key) REFERENCES art_source (business_id, key)
);

CREATE TABLE art_knowledge_link (
    business_id  uuid NOT NULL,
    from_key     text NOT NULL,
    to_key       text NOT NULL,
    kind         text NOT NULL CHECK (kind IN ('influenced_by', 'reacts_against',
                     'pairs_with', 'contrasts_with', 'part_of', 'uses', 'evokes', 'risks',
                     'alternative_to', 'related')),
    note         text NOT NULL DEFAULT '',
    origin       text NOT NULL CHECK (origin IN ('seed', 'person', 'research', 'model')),
    PRIMARY KEY (business_id, from_key, to_key, kind),
    CHECK (from_key <> to_key),
    FOREIGN KEY (business_id, from_key) REFERENCES art_knowledge (business_id, key),
    FOREIGN KEY (business_id, to_key) REFERENCES art_knowledge (business_id, key)
);
CREATE INDEX art_knowledge_link_to_idx ON art_knowledge_link (business_id, to_key);

CREATE TABLE creative_study (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id    uuid NOT NULL REFERENCES business(id),
    run_id         uuid REFERENCES generation_run(id),
    batch_key      text NOT NULL UNIQUE,
    understanding  jsonb NOT NULL,
    research       jsonb NOT NULL,
    version        text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX creative_study_business_idx ON creative_study (business_id, created_at);

CREATE TABLE art_knowledge_use (
    id             bigserial PRIMARY KEY,
    business_id    uuid NOT NULL,
    knowledge_key  text NOT NULL,
    stage          text NOT NULL CHECK (stage IN ('study', 'concept', 'direction', 'critique',
                       'refinement')),
    batch_key      text NOT NULL DEFAULT '',
    run_id         uuid REFERENCES generation_run(id),
    concept_id     uuid REFERENCES creative_concept(id),
    artwork_id     uuid REFERENCES artwork(id),
    note           text NOT NULL DEFAULT '',
    created_at     timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (business_id, knowledge_key) REFERENCES art_knowledge (business_id, key)
);
CREATE INDEX art_knowledge_use_key_idx ON art_knowledge_use (business_id, knowledge_key);
CREATE INDEX art_knowledge_use_artwork_idx ON art_knowledge_use (artwork_id);
CREATE INDEX art_knowledge_use_concept_idx ON art_knowledge_use (concept_id);
-- One row per entry, stage and concept (or batch): replays and resumes add nothing.
CREATE UNIQUE INDEX art_knowledge_use_once_idx ON art_knowledge_use
    (business_id, knowledge_key, stage, batch_key, COALESCE(concept_id::text, ''),
     COALESCE(artwork_id::text, ''));

GRANT SELECT, INSERT, UPDATE ON art_source, art_knowledge, creative_study TO factory_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON art_knowledge_citation, art_knowledge_link TO factory_app;
GRANT SELECT, INSERT, UPDATE ON art_knowledge_use TO factory_app;
GRANT USAGE, SELECT ON SEQUENCE art_knowledge_use_id_seq TO factory_app;

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['art_source', 'art_knowledge', 'art_knowledge_citation',
                             'art_knowledge_link', 'creative_study', 'art_knowledge_use']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY %I ON %I FOR SELECT TO factory_app '
                       'USING (app_can_read(business_id, %L))', t || '_read', t, 'design_assets');
        EXECUTE format('CREATE POLICY %I ON %I FOR INSERT TO factory_app '
                       'WITH CHECK (business_id = app_current_business())', t || '_insert', t);
    END LOOP;
    FOREACH t IN ARRAY ARRAY['art_source', 'art_knowledge', 'art_knowledge_citation',
                             'art_knowledge_link', 'creative_study', 'art_knowledge_use']
    LOOP
        EXECUTE format('CREATE POLICY %I ON %I FOR UPDATE TO factory_app '
                       'USING (business_id = app_current_business()) '
                       'WITH CHECK (business_id = app_current_business())', t || '_update', t);
    END LOOP;
    FOREACH t IN ARRAY ARRAY['art_knowledge_citation', 'art_knowledge_link']
    LOOP
        EXECUTE format('CREATE POLICY %I ON %I FOR DELETE TO factory_app '
                       'USING (business_id = app_current_business())', t || '_delete', t);
    END LOOP;
END $$;

-- Benchmarks (ADR 0032): which pipelines the two arms ran and who judged them. Existing
-- benchmarks compared the legacy prompts with the v1 engine, judged by the v1 review.
ALTER TABLE creative_benchmark
    ADD COLUMN baseline text NOT NULL DEFAULT 'legacy'
        CHECK (baseline IN ('legacy', 'engine_v1')),
    ADD COLUMN engine_version text NOT NULL DEFAULT 'v1'
        CHECK (engine_version IN ('v1', 'v2')),
    ADD COLUMN judge text NOT NULL DEFAULT '';
