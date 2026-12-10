-- 0014: derived artwork keeps a link to the artwork it was made from.
--
-- Runs that start from an artwork (develop_brand, expand, ...) make new pieces that are
-- not revisions or variations of the source but are derived from it. Before this, their
-- lineage lived only in generation_output / brand_source; now the artwork row itself
-- points at its parent with relation 'derived'. Backfills rows made before 0014.

ALTER TABLE artwork DROP CONSTRAINT artwork_relation_to_parent_check;
ALTER TABLE artwork ADD CONSTRAINT artwork_relation_to_parent_check
    CHECK (relation_to_parent IN ('revision', 'variation', 'combination', 'colorway', 'derived'));

-- Artwork recorded as an output of a run whose source was an artwork.
UPDATE artwork w
   SET parent_artwork_id = (r.config -> 'source' ->> 'id')::uuid,
       relation_to_parent = 'derived'
  FROM generation_output o
  JOIN generation_run r ON r.id = o.run_id
 WHERE o.artwork_id = w.id
   AND r.config -> 'source' ->> 'kind' = 'artwork'
   AND w.parent_artwork_id IS NULL
   AND w.id <> (r.config -> 'source' ->> 'id')::uuid
   AND EXISTS (SELECT 1 FROM artwork p
                WHERE p.id = (r.config -> 'source' ->> 'id')::uuid
                  AND p.business_id = w.business_id);

-- Brand images made for a brand whose identity came from exactly one source artwork.
UPDATE artwork w
   SET parent_artwork_id = s.artwork_id,
       relation_to_parent = 'derived'
  FROM brand_source s
 WHERE s.brand_id = w.brand_id
   AND s.business_id = w.business_id
   AND s.relation = 'signature'
   AND s.artwork_id IS NOT NULL
   AND s.artwork_id <> w.id
   AND w.mode LIKE 'brand\_%'
   AND w.parent_artwork_id IS NULL
   AND (SELECT count(*) FROM brand_source s2
         WHERE s2.brand_id = w.brand_id AND s2.relation = 'signature'
           AND s2.artwork_id IS NOT NULL) = 1;
