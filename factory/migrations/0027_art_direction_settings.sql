-- Art direction settings (ADR 0033).
--
-- creative_direction gains the person's art direction, kept as structured settings every
--   stage of the pipeline reads:
--   controls          the six simple settings (interpretation, art maturity, visual
--                     intensity, detail, gym imagery, anime influence), e.g.
--                     {"interpretation": "symbolic", "maturity": "mature"}; a missing key
--                     means the setting is left open.
--   interpretations   advanced: the interpretation methods a batch rotates through
--                     (literal, symbolic, metaphorical, psychological, mythological,
--                     abstract, narrative, atmospheric, minimalist); empty = from the
--                     Interpretation setting.
--   audience, subject_matter, meaning
--                     separate inputs: who it is for, what it may show, what it means. The
--                     audience never decides what is drawn.
--   avoid_look        looks to avoid (art direction, not content exclusions).
--   reference_traits  what the person likes about each reference image:
--                     [{"kind": "artwork"|"upload", "id": uuid, "aspects": [...],
--                       "guidance": "..."}]; guidance is written by a look at the image and
--                     can be edited.
--   reference_guidance the combined guidance from all references (editable), used by every
--                     batch of the direction.
--   type_layout       where the separately set slogan goes on the garment: above the art
--                     or behind it.
-- creative_feedback gains the scope 'direction' (feedback for one saved direction) and the
--   quick tags of the art direction overhaul (too literal, too cartoony, too childish, too
--   simple, too much gym imagery, needs more symbolism, more mature, more artistic, more
--   like this). Existing rows are unchanged.

ALTER TABLE creative_direction
    ADD COLUMN controls jsonb NOT NULL DEFAULT '{}',
    ADD COLUMN interpretations jsonb NOT NULL DEFAULT '[]',
    ADD COLUMN audience text NOT NULL DEFAULT '' CHECK (length(audience) <= 300),
    ADD COLUMN subject_matter text NOT NULL DEFAULT '' CHECK (length(subject_matter) <= 300),
    ADD COLUMN meaning text NOT NULL DEFAULT '' CHECK (length(meaning) <= 300),
    ADD COLUMN avoid_look jsonb NOT NULL DEFAULT '[]',
    ADD COLUMN reference_traits jsonb NOT NULL DEFAULT '[]',
    ADD COLUMN reference_guidance text NOT NULL DEFAULT ''
        CHECK (length(reference_guidance) <= 1500),
    ADD COLUMN type_layout text NOT NULL DEFAULT 'above'
        CHECK (type_layout IN ('above', 'behind'));

ALTER TABLE creative_feedback ADD COLUMN direction_id uuid REFERENCES creative_direction(id);
ALTER TABLE creative_feedback DROP CONSTRAINT IF EXISTS creative_feedback_tag_check;
ALTER TABLE creative_feedback ADD CONSTRAINT creative_feedback_tag_check
    CHECK (tag IN ('favorite', 'would_wear', 'too_generic', 'too_cluttered', 'wrong_style',
                   'weak_slogan', 'too_literal', 'too_cartoony', 'too_childish', 'too_simple',
                   'too_much_gym', 'needs_symbolism', 'more_mature', 'more_artistic',
                   'more_like_this'));
ALTER TABLE creative_feedback DROP CONSTRAINT IF EXISTS creative_feedback_scope_check;
ALTER TABLE creative_feedback ADD CONSTRAINT creative_feedback_scope_check
    CHECK (scope IN ('design', 'project', 'direction', 'future'));
ALTER TABLE creative_feedback ADD CONSTRAINT creative_feedback_direction_scope
    CHECK (scope <> 'direction' OR direction_id IS NOT NULL);
CREATE INDEX creative_feedback_direction_idx ON creative_feedback (direction_id)
    WHERE direction_id IS NOT NULL;
