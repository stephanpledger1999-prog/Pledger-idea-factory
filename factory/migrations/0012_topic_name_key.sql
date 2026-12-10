-- 0012: a topic name is unique per business and niche after normalising case, spacing and
-- punctuation ("Wolf-Winter" and "wolf winter" are the same topic), so overlapping discovery
-- runs cannot store the same topic twice. Mirrors generation/topics.py::_norm for ASCII.

CREATE UNIQUE INDEX art_topic_name_key ON art_topic (
    business_id,
    niche,
    btrim(regexp_replace(lower(name), '[^[:alnum:]]+', ' ', 'g'))
);
