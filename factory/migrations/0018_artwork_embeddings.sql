-- 0017: Image embeddings for artwork (ADR 0024): visual similarity search and artwork
-- duplicate detection with a local CLIP image model (no API). Vectors are versioned by
-- model and by the master file's hash, so a changed master or a new model never mixes
-- with old vectors.

CREATE TABLE artwork_embedding (
    artwork_id  uuid NOT NULL REFERENCES artwork(id),
    business_id uuid NOT NULL REFERENCES business(id),
    model       text NOT NULL,
    sha256      text NOT NULL,          -- the master asset file the vector was made from
    dims        integer NOT NULL CHECK (dims > 0),
    vec         vector NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (artwork_id, model, sha256),
    CHECK (vector_dims(vec) = dims)
);
CREATE INDEX artwork_embedding_model_idx ON artwork_embedding (business_id, model);

GRANT SELECT, INSERT ON artwork_embedding TO factory_app;
ALTER TABLE artwork_embedding ENABLE ROW LEVEL SECURITY;
CREATE POLICY artwork_embedding_read ON artwork_embedding FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'design_assets'));
CREATE POLICY artwork_embedding_insert ON artwork_embedding FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
