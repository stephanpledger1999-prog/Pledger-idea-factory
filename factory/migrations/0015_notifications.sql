-- 0015: notifications and new-content tracking (ADR 0022).
--
-- Two separate records, both written by triggers in the same transaction as the content
-- they describe, so they exist only for work that was actually committed:
--
--   content_event  one row per new or changed item (an idea, artwork, brand, project member…).
--                  It drives the "new" counters beside the sidebar sections, the New badges
--                  and the per-project / per-brand counts. Read state is per person
--                  (content_read), so Stephan opening an artwork leaves it new for Dani.
--   notification   what the Notification Center shows: grouped ("100 new ideas") and
--                  readable, with its own per-person read state (notification_read).
--
-- Duplicates: every event carries a dedupe_key that is unique, so a workflow retry or a
-- recovery that writes the same thing again adds nothing. Grouping: events of one kind in
-- the same job (app.job_id, set for every process an app job starts) or within 30 minutes
-- of each other join one notification; each item keeps its own unread state.
--
-- The activity log (audit_log, external_operation) is unchanged and stays the detailed
-- operational record; nothing here replaces it.

-- What each kind of notification is: wording, category, priority, sidebar section.
-- Other features add their kinds with an INSERT (for example the equipment registry).
CREATE TABLE notification_kind (
    kind      text PRIMARY KEY,
    category  text NOT NULL CHECK (category IN ('creative', 'review', 'workflow', 'operations',
                                                 'subscription', 'budget', 'error', 'research',
                                                 'recommendation')),
    priority  text NOT NULL CHECK (priority IN ('low', 'normal', 'high', 'critical')),
    section   text NOT NULL,          -- sidebar section key (ideas, artwork, execution, …)
    singular  text NOT NULL,          -- "New idea"
    plural    text NOT NULL,          -- "{n} new ideas"
    notify    boolean NOT NULL DEFAULT true   -- false: counts as new content, no notification
);
INSERT INTO notification_kind VALUES
    ('idea_generated',      'creative',       'normal',   'ideas',       'New idea',                       '{n} new ideas', true),
    ('idea_updated',        'creative',       'low',      'ideas',       'Idea revised',                   '{n} ideas revised', false),
    ('idea_developed',      'creative',       'normal',   'ideas',       'Idea developed',                 '{n} ideas developed', true),
    ('review_waiting',      'review',         'normal',   'review',      'Idea waiting for your review',   '{n} ideas waiting for review', true),
    ('artwork_generated',   'creative',       'normal',   'artwork',     'New artwork',                    '{n} new artworks', true),
    ('artwork_version',     'creative',       'low',      'artwork_versions', 'New colour version',       '{n} new colour versions', true),
    ('product_design',      'creative',       'normal',   'artwork',     'New product design',             '{n} new product designs', true),
    ('visual_created',      'creative',       'normal',   'studio',      'New image in the Studio',        '{n} new images in the Studio', true),
    ('category_discovered', 'research',       'normal',   'themes',      'New category discovered',        '{n} new categories discovered', true),
    ('area_discovered',     'research',       'normal',   'areas',       'New creative area discovered',   '{n} new creative areas discovered', true),
    ('topic_discovered',    'research',       'normal',   'topics',      'New art topic discovered',       '{n} new art topics discovered', true),
    ('project_created',     'creative',       'normal',   'projects',    'New creative project',           '{n} new creative projects', true),
    ('collection_created',  'creative',       'normal',   'collections', 'New collection',                 '{n} new collections', true),
    ('project_content',     'creative',       'normal',   'projects',    'New item in a project',          '{n} new items', true),
    ('collection_content',  'creative',       'normal',   'collections', 'New item in a collection',       '{n} new items', true),
    ('brand_created',       'creative',       'normal',   'brands',      'New brand',                      '{n} new brands', true),
    ('brand_developed',     'creative',       'normal',   'brands',      'Brand developed further',        '{n} brand updates', true),
    ('universe_created',    'creative',       'normal',   'universes',   'New universe',                   '{n} new universes', true),
    ('character_created',   'creative',       'normal',   'universes',   'New character',                  '{n} new characters', true),
    ('recommendation',      'recommendation', 'normal',   'projects',    'New project recommendation',     '{n} new project recommendations', true),
    ('exclusion_suggested', 'recommendation', 'low',      'exclusions',  'New exclusion suggestion',       '{n} new exclusion suggestions', true),
    ('run_done',            'workflow',       'normal',   'execution',   'Generation run finished',        '{n} generation runs finished', true),
    ('run_partial',         'workflow',       'normal',   'execution',   'Generation run partly finished', '{n} generation runs partly finished', true),
    ('run_stopped',         'workflow',       'low',      'execution',   'Generation run stopped',         '{n} generation runs stopped', true),
    ('run_failed',          'error',          'high',     'execution',   'Generation run failed',          '{n} generation runs failed', true),
    ('run_blocked',         'error',          'high',     'execution',   'Generation run blocked',         '{n} generation runs blocked', true),
    ('job_done',            'workflow',       'normal',   'execution',   'Job finished',                   '{n} jobs finished', true),
    ('job_cancelled',       'workflow',       'low',      'execution',   'Job cancelled',                  '{n} jobs cancelled', true),
    ('job_failed',          'error',          'high',     'execution',   'Job failed',                     '{n} jobs failed', true),
    ('ai_call_failed',      'error',          'high',     'execution',   'AI call failed',                 '{n} AI calls failed', true),
    ('ai_call_uncertain',   'error',          'high',     'execution',   'AI call outcome uncertain',      '{n} AI calls with an uncertain outcome', true),
    ('output_rejected',     'error',          'normal',   'execution',   'Generated output failed validation', '{n} generated outputs failed validation', true),
    ('usage_limit',         'subscription',   'critical', 'execution',   'Subscription usage limit reached', '{n} subscription usage limits reached', true),
    ('usage_restored',      'subscription',   'normal',   'execution',   'Subscription available again',   '{n} subscriptions available again', true),
    ('factory_paused',      'operations',     'high',     'execution',   'Factory paused',                 'Factory paused {n} times', true),
    ('factory_stopped',     'operations',     'critical', 'execution',   'Factory stopped',                'Factory stopped {n} times', true),
    ('factory_resumed',     'operations',     'low',      'execution',   'Factory resumed',                'Factory resumed {n} times', true),
    ('budget_warning',      'budget',         'high',     'budgets',     'Budget 80% used',                '{n} budgets 80% used', true),
    ('budget_reached',      'budget',         'critical', 'budgets',     'Budget limit reached',           '{n} budget limits reached', true),
    ('budget_overrun',      'budget',         'critical', 'budgets',     'Spending went over a reservation', '{n} spending overruns', true);

CREATE TABLE content_event (
    id           bigserial PRIMARY KEY,
    business_id  uuid NOT NULL REFERENCES business(id),
    kind         text NOT NULL REFERENCES notification_kind(kind),
    section      text NOT NULL,
    entity_type  text NOT NULL,
    entity_id    uuid NOT NULL,
    title        text NOT NULL DEFAULT '',
    actor        text,                -- the person who made it by hand (not new for them)
    job_id       text,                -- the app job whose process wrote it
    project_id   uuid,                -- collection / project the item was added to
    brand_id     uuid,
    universe_id  uuid,
    notification_id bigint,
    dedupe_key   text NOT NULL UNIQUE,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX content_event_section_idx ON content_event (business_id, section, created_at DESC);
CREATE INDEX content_event_entity_idx ON content_event (entity_type, entity_id);
CREATE INDEX content_event_project_idx ON content_event (project_id) WHERE project_id IS NOT NULL;
CREATE INDEX content_event_brand_idx ON content_event (brand_id) WHERE brand_id IS NOT NULL;
CREATE INDEX content_event_notification_idx ON content_event (notification_id);

-- Per person: when they last opened an item. read_at NULL = marked unread on purpose.
CREATE TABLE content_read (
    business_id  uuid NOT NULL REFERENCES business(id),
    operator     text NOT NULL,
    entity_type  text NOT NULL,
    entity_id    uuid NOT NULL,
    section      text,                -- for items marked unread that have no event
    read_at      timestamptz,
    PRIMARY KEY (business_id, operator, entity_type, entity_id)
);

CREATE TABLE notification (
    id              bigserial PRIMARY KEY,
    environment     environment_name NOT NULL,
    business_id     uuid REFERENCES business(id),  -- NULL: about the whole environment
    kind            text NOT NULL REFERENCES notification_kind(kind),
    group_key       text,
    item_count      integer NOT NULL DEFAULT 1 CHECK (item_count >= 1),
    last_title      text NOT NULL DEFAULT '',
    detail          text NOT NULL DEFAULT '',
    entity_type     text,             -- the single subject, when there is one
    entity_id       uuid,
    source_workflow text,
    actor           text,
    job_id          text,
    project_id      uuid,
    brand_id        uuid,
    universe_id     uuid,
    dedupe_key      text UNIQUE,      -- one-off notifications (a run that failed, …)
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX notification_recent_idx ON notification (environment, updated_at DESC);
CREATE INDEX notification_group_idx ON notification (group_key, updated_at DESC);

-- The items a grouped notification stands for ("show me those 100 ideas").
CREATE TABLE notification_item (
    notification_id bigint NOT NULL REFERENCES notification(id) ON DELETE CASCADE,
    entity_type     text NOT NULL,
    entity_id       uuid NOT NULL,
    added_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (notification_id, entity_type, entity_id)
);
CREATE INDEX notification_item_entity_idx ON notification_item (entity_type, entity_id);

-- Per person. A notification that grew after it was read (updated_at > read_at) is unread.
CREATE TABLE notification_read (
    environment     environment_name NOT NULL,
    operator        text NOT NULL,
    notification_id bigint NOT NULL REFERENCES notification(id) ON DELETE CASCADE,
    read_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (environment, operator, notification_id)
);

CREATE TABLE notification_preference (
    environment environment_name NOT NULL,
    operator    text NOT NULL,
    prefs       jsonb NOT NULL DEFAULT '{}',
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (environment, operator)
);

-- Follow or mute a project, brand, universe, category (theme) or creative area.
CREATE TABLE notification_follow (
    business_id uuid NOT NULL REFERENCES business(id),
    operator    text NOT NULL,
    target_type text NOT NULL CHECK (target_type IN ('project', 'brand', 'universe', 'theme',
                                                     'area')),
    target_id   uuid NOT NULL,
    mode        text NOT NULL CHECK (mode IN ('follow', 'mute')),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, operator, target_type, target_id)
);

-- ---- writing events ------------------------------------------------------------------

-- Add one item to a notification: join the open group for (kind, scope, job or 30-minute
-- window, person) or start one. Serialized per group so parallel writers don't split it.
CREATE FUNCTION notification_add(
    p_env environment_name, p_business uuid, p_kind text, p_entity_type text,
    p_entity_id uuid, p_title text, p_detail text, p_actor text, p_job text,
    p_project uuid, p_brand uuid, p_universe uuid, p_source text, p_dedupe text
) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_group text;
    v_id bigint;
    v_new boolean;
BEGIN
    IF p_dedupe IS NOT NULL THEN
        -- A one-off (a run that failed): never grouped, never repeated.
        INSERT INTO notification (environment, business_id, kind, item_count, last_title,
                                  detail, entity_type, entity_id, source_workflow, actor,
                                  job_id, project_id, brand_id, universe_id, dedupe_key)
        VALUES (p_env, p_business, p_kind, 1, coalesce(p_title, ''), coalesce(p_detail, ''),
                p_entity_type, p_entity_id, p_source, p_actor, p_job, p_project, p_brand,
                p_universe, p_dedupe)
        ON CONFLICT (dedupe_key) DO NOTHING
        RETURNING id INTO v_id;
        IF v_id IS NOT NULL AND p_entity_id IS NOT NULL THEN
            INSERT INTO notification_item (notification_id, entity_type, entity_id)
            VALUES (v_id, p_entity_type, p_entity_id) ON CONFLICT DO NOTHING;
        END IF;
    ELSE
        v_group := concat_ws('|', p_env::text, p_business::text, p_kind,
                             coalesce(p_project::text, '-'), coalesce(p_brand::text, '-'),
                             coalesce(p_universe::text, '-'),
                             coalesce(p_actor, 'factory'), coalesce('job:' || p_job, 'time'));
        PERFORM pg_advisory_xact_lock(hashtextextended(v_group, 0));
        SELECT id INTO v_id FROM notification
         WHERE group_key = v_group
           AND (p_job IS NOT NULL OR updated_at > now() - interval '30 minutes')
         ORDER BY updated_at DESC LIMIT 1;
        IF v_id IS NULL THEN
            INSERT INTO notification (environment, business_id, kind, group_key, item_count,
                                      last_title, detail, entity_type, entity_id,
                                      source_workflow, actor, job_id, project_id, brand_id,
                                      universe_id)
            VALUES (p_env, p_business, p_kind, v_group, 1, coalesce(p_title, ''),
                    coalesce(p_detail, ''), p_entity_type, p_entity_id, p_source, p_actor,
                    p_job, p_project, p_brand, p_universe)
            RETURNING id INTO v_id;
            IF p_entity_id IS NOT NULL THEN
                INSERT INTO notification_item (notification_id, entity_type, entity_id)
                VALUES (v_id, p_entity_type, p_entity_id);
            END IF;
        ELSE
            -- A new member counts once; a new event about a member already in the group
            -- (another revision) still refreshes it, so it is unread and on top again.
            v_new := true;
            IF p_entity_id IS NOT NULL THEN
                INSERT INTO notification_item (notification_id, entity_type, entity_id)
                VALUES (v_id, p_entity_type, p_entity_id) ON CONFLICT DO NOTHING;
                v_new := FOUND;
            END IF;
            UPDATE notification
               SET item_count = item_count + CASE WHEN v_new THEN 1 ELSE 0 END,
                   last_title = coalesce(p_title, last_title),
                   detail = coalesce(p_detail, ''),
                   entity_type = CASE WHEN v_new THEN NULL ELSE entity_type END,
                   entity_id = CASE WHEN v_new THEN NULL ELSE entity_id END,
                   updated_at = clock_timestamp()
             WHERE id = v_id;
        END IF;
    END IF;
    IF v_id IS NOT NULL THEN
        PERFORM pg_notify('factory_notify', p_kind);
    END IF;
    RETURN v_id;
END $$;

-- Record that an item is new (and notify about it unless its kind says not to).
-- Called by triggers; other features call it from their own triggers too.
CREATE FUNCTION notify_content(
    p_business uuid, p_kind text, p_entity_type text, p_entity_id uuid, p_title text,
    p_dedupe text DEFAULT NULL, p_project uuid DEFAULT NULL, p_brand uuid DEFAULT NULL,
    p_universe uuid DEFAULT NULL, p_source text DEFAULT NULL
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    k notification_kind%ROWTYPE;
    v_event bigint;
    v_actor text := nullif(current_setting('app.notify_actor', true), '');
    v_job text := nullif(current_setting('app.job_id', true), '');
    v_env environment_name;
    v_notification bigint;
BEGIN
    SELECT * INTO k FROM notification_kind WHERE kind = p_kind;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'unknown notification kind %', p_kind;
    END IF;
    INSERT INTO content_event (business_id, kind, section, entity_type, entity_id, title,
                               actor, job_id, project_id, brand_id, universe_id, dedupe_key)
    VALUES (p_business, p_kind, k.section, p_entity_type, p_entity_id,
            left(coalesce(p_title, ''), 300), v_actor, v_job, p_project, p_brand, p_universe,
            coalesce(p_dedupe, p_kind || ':' || p_entity_type || ':' || p_entity_id::text))
    ON CONFLICT (dedupe_key) DO NOTHING
    RETURNING id INTO v_event;
    IF v_event IS NULL THEN
        RETURN;  -- already recorded (a retry or a recovery wrote it again)
    END IF;
    IF k.notify THEN
        SELECT w.environment INTO v_env FROM business b JOIN workspace w ON w.id = b.workspace_id
         WHERE b.id = p_business;
        v_notification := notification_add(v_env, p_business, p_kind, p_entity_type,
                                           p_entity_id, left(coalesce(p_title, ''), 300), NULL,
                                           v_actor, v_job, p_project, p_brand, p_universe,
                                           p_source, NULL);
        UPDATE content_event SET notification_id = v_notification WHERE id = v_event;
    ELSE
        PERFORM pg_notify('factory_notify', p_kind);
    END IF;
END $$;

-- An operational one-off (run finished, call failed, limit reached, budget warning…).
CREATE FUNCTION notify_operation(
    p_env environment_name, p_business uuid, p_kind text, p_title text, p_detail text,
    p_dedupe text, p_entity_type text DEFAULT NULL, p_entity_id uuid DEFAULT NULL,
    p_source text DEFAULT NULL, p_project uuid DEFAULT NULL
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notification_add(p_env, p_business, p_kind, p_entity_type, p_entity_id,
                             left(coalesce(p_title, ''), 300), left(coalesce(p_detail, ''), 2000),
                             nullif(current_setting('app.notify_actor', true), ''),
                             nullif(current_setting('app.job_id', true), ''),
                             p_project, NULL, NULL, p_source, p_dedupe);
END $$;

-- Grouped operational events (calls failing one after another): grouped like content.
CREATE FUNCTION notify_operation_grouped(
    p_env environment_name, p_kind text, p_entity_type text, p_entity_id uuid, p_title text,
    p_detail text, p_source text
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notification_add(p_env, NULL, p_kind, p_entity_type, p_entity_id,
                             left(coalesce(p_title, ''), 300), left(coalesce(p_detail, ''), 2000),
                             NULL, nullif(current_setting('app.job_id', true), ''),
                             NULL, NULL, NULL, p_source, NULL);
END $$;

-- ---- triggers on content -------------------------------------------------------------

CREATE FUNCTION trg_notify_idea_version() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_brand uuid;
BEGIN
    SELECT brand_id INTO v_brand FROM idea WHERE id = NEW.idea_id;
    IF NEW.version = 1 THEN
        PERFORM notify_content(NEW.business_id, 'idea_generated', 'idea', NEW.idea_id,
                               NEW.title, NULL, NULL, v_brand, NULL, NEW.created_by);
    ELSE
        PERFORM notify_content(NEW.business_id, 'idea_updated', 'idea', NEW.idea_id, NEW.title,
                               'idea_updated:' || NEW.idea_id || ':' || NEW.version, NULL,
                               v_brand, NULL, NEW.created_by);
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER idea_version_notify AFTER INSERT ON idea_version
    FOR EACH ROW EXECUTE FUNCTION trg_notify_idea_version();

CREATE FUNCTION trg_notify_idea_layer() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    IF NEW.to_layer = 'human_review' THEN
        PERFORM notify_content(NEW.business_id, 'review_waiting', 'idea', NEW.idea_id,
                               (SELECT v.title FROM idea i JOIN idea_version v
                                  ON v.idea_id = i.id AND v.version = i.current_version
                                WHERE i.id = NEW.idea_id),
                               'review_waiting:' || NEW.id, NULL,
                               (SELECT i.brand_id FROM idea i WHERE i.id = NEW.idea_id), NULL,
                               NEW.actor);
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER idea_layer_event_notify AFTER INSERT ON idea_layer_event
    FOR EACH ROW EXECUTE FUNCTION trg_notify_idea_layer();

CREATE FUNCTION trg_notify_idea_development() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notify_content(NEW.business_id, 'idea_developed', 'idea', NEW.idea_id,
                           (SELECT v.title FROM idea i JOIN idea_version v
                              ON v.idea_id = i.id AND v.version = i.current_version
                            WHERE i.id = NEW.idea_id),
                           'idea_developed:' || NEW.idea_id || ':' || NEW.version, NULL,
                           (SELECT brand_id FROM idea WHERE id = NEW.idea_id), NULL,
                           'develop');
    RETURN NULL;
END $$;
CREATE TRIGGER idea_development_notify AFTER INSERT ON idea_development
    FOR EACH ROW EXECUTE FUNCTION trg_notify_idea_development();

CREATE FUNCTION trg_notify_artwork() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    IF NEW.relation_to_parent = 'colorway' THEN
        PERFORM notify_content(NEW.business_id, 'artwork_version', 'artwork', NEW.id, NEW.title,
                               NULL, NULL, NEW.brand_id, NEW.universe_id, NEW.mode);
    ELSE
        PERFORM notify_content(NEW.business_id, 'artwork_generated', 'artwork', NEW.id,
                               NEW.title, NULL, NULL, NEW.brand_id, NEW.universe_id, NEW.mode);
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER artwork_notify AFTER INSERT ON artwork
    FOR EACH ROW EXECUTE FUNCTION trg_notify_artwork();

CREATE FUNCTION trg_notify_adaptation() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notify_content(NEW.business_id, 'product_design', 'artwork', NEW.artwork_id,
                           (SELECT title FROM artwork WHERE id = NEW.artwork_id)
                               || ' · ' || NEW.product_kind,
                           'product_design:' || NEW.id, NULL,
                           (SELECT brand_id FROM artwork WHERE id = NEW.artwork_id), NULL,
                           'adapt');
    RETURN NULL;
END $$;
CREATE TRIGGER product_adaptation_notify AFTER INSERT ON product_adaptation
    FOR EACH ROW EXECUTE FUNCTION trg_notify_adaptation();

-- Images made for ideas (Studio). Artwork masters have no idea and are covered above.
CREATE FUNCTION trg_notify_asset() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    IF NEW.idea_id IS NOT NULL THEN
        PERFORM notify_content(NEW.business_id, 'visual_created', 'asset', NEW.id,
                               left(NEW.brief, 160), NULL, NULL, NEW.brand_id, NULL, 'visualize');
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER asset_notify AFTER INSERT ON asset
    FOR EACH ROW EXECUTE FUNCTION trg_notify_asset();

CREATE FUNCTION trg_notify_theme() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notify_content(NEW.business_id, 'category_discovered', 'theme', NEW.id, NEW.name,
                           NULL, NULL, NULL, NULL, 'themes');
    RETURN NULL;
END $$;
CREATE TRIGGER theme_notify AFTER INSERT ON theme
    FOR EACH ROW EXECUTE FUNCTION trg_notify_theme();

CREATE FUNCTION trg_notify_area() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    IF NEW.origin = 'discovered' THEN
        PERFORM notify_content(NEW.business_id, 'area_discovered', 'area', NEW.id, NEW.name,
                               NULL, NULL, NULL, NULL, 'taxonomy');
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER creative_area_notify AFTER INSERT ON creative_area
    FOR EACH ROW EXECUTE FUNCTION trg_notify_area();

CREATE FUNCTION trg_notify_topic() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notify_content(NEW.business_id, 'topic_discovered', 'topic', NEW.id, NEW.name,
                           NULL, NULL, NULL, NULL, 'discover_topics');
    RETURN NULL;
END $$;
CREATE TRIGGER art_topic_notify AFTER INSERT ON art_topic
    FOR EACH ROW EXECUTE FUNCTION trg_notify_topic();

CREATE FUNCTION trg_notify_collection() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notify_content(NEW.business_id,
                           CASE WHEN NEW.kind = 'collection' THEN 'collection_created'
                                ELSE 'project_created' END,
                           'project', NEW.id, NEW.name, NULL, NULL, NEW.brand_id,
                           NEW.universe_id, 'projects');
    RETURN NULL;
END $$;
CREATE TRIGGER collection_notify AFTER INSERT ON collection
    FOR EACH ROW EXECUTE FUNCTION trg_notify_collection();

-- Something added to a project or collection. The event is about the item itself, so
-- opening that artwork (anywhere) clears it in the library and in the project alike.
-- Invoker rights: called from the (definer) triggers it reads as the owner; called by the
-- app role it reads through that role's row-level security, so no title crosses businesses.
CREATE FUNCTION notify_entity_title(p_type text, p_id uuid) RETURNS text
LANGUAGE sql STABLE SECURITY INVOKER SET search_path = public AS $$
    SELECT CASE p_type
        WHEN 'artwork' THEN (SELECT title FROM artwork WHERE id = p_id)
        WHEN 'idea' THEN (SELECT v.title FROM idea i JOIN idea_version v
                            ON v.idea_id = i.id AND v.version = i.current_version
                          WHERE i.id = p_id)
        WHEN 'asset' THEN (SELECT left(brief, 160) FROM asset WHERE id = p_id)
        WHEN 'brand' THEN (SELECT name FROM brand WHERE id = p_id)
        WHEN 'character' THEN (SELECT name FROM character WHERE id = p_id)
        WHEN 'universe' THEN (SELECT name FROM universe WHERE id = p_id)
        WHEN 'adaptation' THEN (SELECT a.title || ' · ' || p.product_kind
                                FROM product_adaptation p JOIN artwork a ON a.id = p.artwork_id
                                WHERE p.id = p_id)
    END
$$;

CREATE FUNCTION trg_notify_member() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_type text;
    v_id uuid;
    c collection%ROWTYPE;
BEGIN
    IF NEW.note IS NOT NULL OR NEW.state = 'declined' THEN
        RETURN NULL;
    END IF;
    SELECT * INTO c FROM collection WHERE id = NEW.collection_id;
    v_type := CASE WHEN NEW.artwork_id IS NOT NULL THEN 'artwork'
                   WHEN NEW.idea_id IS NOT NULL THEN 'idea'
                   WHEN NEW.asset_id IS NOT NULL THEN 'asset'
                   WHEN NEW.brand_id IS NOT NULL THEN 'brand'
                   WHEN NEW.character_id IS NOT NULL THEN 'character'
                   WHEN NEW.universe_id IS NOT NULL THEN 'universe'
                   ELSE 'adaptation' END;
    v_id := coalesce(NEW.artwork_id, NEW.idea_id, NEW.asset_id, NEW.brand_id, NEW.character_id,
                     NEW.universe_id, NEW.adaptation_id);
    PERFORM notify_content(NEW.business_id,
                           CASE WHEN c.kind = 'collection' THEN 'collection_content'
                                ELSE 'project_content' END,
                           v_type, v_id, notify_entity_title(v_type, v_id),
                           -- One event per membership row: a re-add after removal is a new event,
                           -- a retried insert of the same row is not.
                           'member:' || NEW.id,
                           NEW.collection_id, c.brand_id, c.universe_id,
                           CASE WHEN NEW.source_run_id IS NOT NULL THEN 'generation_run'
                                ELSE 'projects' END);
    RETURN NULL;
END $$;
CREATE TRIGGER collection_member_notify AFTER INSERT ON collection_member
    FOR EACH ROW EXECUTE FUNCTION trg_notify_member();

CREATE FUNCTION trg_notify_brand() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_business uuid := NEW.business_id;
BEGIN
    PERFORM notify_content(v_business, 'brand_created', 'brand', NEW.id, NEW.name, NULL, NULL,
                           NEW.id, NULL, 'brand');
    RETURN NULL;
END $$;
CREATE TRIGGER brand_notify AFTER INSERT ON brand
    FOR EACH ROW EXECUTE FUNCTION trg_notify_brand();

CREATE FUNCTION trg_notify_brand_concept() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    IF NEW.version > 1 THEN
        PERFORM notify_content(NEW.business_id, 'brand_developed', 'brand', NEW.brand_id,
                               (SELECT name FROM brand WHERE id = NEW.brand_id),
                               'brand_concept:' || NEW.id, NULL, NEW.brand_id, NULL,
                               'develop_brand');
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER brand_concept_notify AFTER INSERT ON brand_concept
    FOR EACH ROW EXECUTE FUNCTION trg_notify_brand_concept();

CREATE FUNCTION trg_notify_universe() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notify_content(NEW.business_id, 'universe_created', 'universe', NEW.id, NEW.name,
                           NULL, NULL, NULL, NEW.id, 'universe');
    RETURN NULL;
END $$;
CREATE TRIGGER universe_notify AFTER INSERT ON universe
    FOR EACH ROW EXECUTE FUNCTION trg_notify_universe();

CREATE FUNCTION trg_notify_character() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notify_content(NEW.business_id, 'character_created', 'character', NEW.id, NEW.name,
                           NULL, NULL, NULL, NEW.universe_id, 'universe');
    RETURN NULL;
END $$;
CREATE TRIGGER character_notify AFTER INSERT ON character
    FOR EACH ROW EXECUTE FUNCTION trg_notify_character();

CREATE FUNCTION trg_notify_proposal() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notify_content(NEW.business_id, 'recommendation', 'proposal', NEW.id, NEW.title,
                           NULL, NEW.collection_id, NULL, NULL, 'proposals');
    RETURN NULL;
END $$;
CREATE TRIGGER project_proposal_notify AFTER INSERT ON project_proposal
    FOR EACH ROW EXECUTE FUNCTION trg_notify_proposal();

CREATE FUNCTION trg_notify_exclusion_suggestion() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notify_content(NEW.business_id, 'exclusion_suggested', 'exclusion_suggestion',
                           NEW.id,
                           coalesce(NEW.keyword, (SELECT name FROM creative_area
                                                  WHERE id = NEW.area_id)) || ': ' || NEW.reason,
                           NULL, NULL, NULL, NULL, 'exclusion_suggestions');
    RETURN NULL;
END $$;
CREATE TRIGGER exclusion_suggestion_notify AFTER INSERT ON exclusion_suggestion
    FOR EACH ROW EXECUTE FUNCTION trg_notify_exclusion_suggestion();

-- ---- triggers on operations ----------------------------------------------------------

CREATE FUNCTION trg_notify_run() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_env environment_name;
    v_kind text;
    v_name text;
BEGIN
    IF NEW.status IS NOT DISTINCT FROM OLD.status
       OR NEW.status NOT IN ('done', 'partial', 'failed', 'blocked', 'stopped') THEN
        RETURN NULL;
    END IF;
    v_kind := 'run_' || CASE NEW.status WHEN 'done' THEN 'done' ELSE NEW.status END;
    SELECT w.environment INTO v_env FROM business b JOIN workspace w ON w.id = b.workspace_id
     WHERE b.id = NEW.business_id;
    v_name := coalesce(NEW.action, NEW.config ->> 'name', 'generation run');
    PERFORM notify_operation(v_env, NEW.business_id, v_kind,
                             initcap(replace(v_name, '_', ' '))
                                 || coalesce(' · ' || (SELECT name FROM collection
                                                       WHERE id = NEW.project_id), ''),
                             coalesce(NEW.summary ->> 'message', NEW.summary ->> 'error',
                                      NEW.summary ->> 'reason', ''),
                             'run:' || NEW.id || ':' || NEW.status || ':'
                                 || coalesce(NEW.finished_at::text, now()::text),
                             'generation_run', NEW.id, 'generation_run', NEW.project_id);
    RETURN NULL;
END $$;
CREATE TRIGGER generation_run_notify AFTER UPDATE OF status ON generation_run
    FOR EACH ROW EXECUTE FUNCTION trg_notify_run();

CREATE FUNCTION trg_notify_operation() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    IF NEW.state IS DISTINCT FROM OLD.state AND NEW.state IN ('failed', 'uncertain') THEN
        PERFORM notify_operation_grouped(
            NEW.environment,
            CASE NEW.state WHEN 'failed' THEN 'ai_call_failed' ELSE 'ai_call_uncertain' END,
            'operation', NEW.id, NEW.workflow || ' on ' || NEW.backend,
            coalesce(NEW.detail, ''), NEW.workflow);
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER external_operation_notify AFTER UPDATE OF state ON external_operation
    FOR EACH ROW EXECUTE FUNCTION trg_notify_operation();

CREATE FUNCTION trg_notify_generation_failure() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    PERFORM notify_operation_grouped(NEW.environment, 'output_rejected', 'generation_failure',
                                     NULL, NEW.workflow,
                                     left(NEW.errors::text, 500), NEW.workflow);
    RETURN NULL;
END $$;
CREATE TRIGGER generation_failure_notify AFTER INSERT ON generation_failure
    FOR EACH ROW EXECUTE FUNCTION trg_notify_generation_failure();

CREATE FUNCTION trg_notify_usage_gate() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_before text;
BEGIN
    SELECT state INTO v_before FROM usage_gate_event
     WHERE environment = NEW.environment AND backend = NEW.backend AND id < NEW.id
     ORDER BY id DESC LIMIT 1;
    IF NEW.state <> 'open' AND v_before IS DISTINCT FROM NEW.state THEN
        PERFORM notify_operation(NEW.environment, NULL, 'usage_limit',
                                 NEW.backend || ': ' || NEW.reason,
                                 CASE WHEN NEW.until IS NOT NULL
                                      THEN 'Paused until ' || to_char(NEW.until, 'YYYY-MM-DD HH24:MI TZ')
                                      ELSE 'Paused until someone reopens it on AI Execution' END,
                                 'gate:' || NEW.id, NULL, NULL, 'usage_gate');
    ELSIF NEW.state = 'open' AND v_before IS NOT NULL AND v_before <> 'open' THEN
        PERFORM notify_operation(NEW.environment, NULL, 'usage_restored',
                                 NEW.backend || ' can be used again', NEW.reason,
                                 'gate:' || NEW.id, NULL, NULL, 'usage_gate');
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER usage_gate_event_notify AFTER INSERT ON usage_gate_event
    FOR EACH ROW EXECUTE FUNCTION trg_notify_usage_gate();

CREATE FUNCTION trg_notify_control() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_kind text;
BEGIN
    v_kind := CASE
        WHEN NEW.to_mode = NEW.from_mode THEN NULL
        WHEN NEW.to_mode = 'paused' THEN 'factory_paused'
        WHEN NEW.to_mode IN ('stopped', 'emergency') THEN 'factory_stopped'
        WHEN NEW.to_mode = 'running' THEN 'factory_resumed'
    END;
    IF v_kind IS NOT NULL THEN
        PERFORM notify_operation(NEW.environment, NULL, v_kind,
                                 initcap(NEW.to_mode) || ' by ' || NEW.actor, NEW.reason,
                                 'control:' || NEW.id, NULL, NULL, 'controls');
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER control_event_notify AFTER INSERT ON control_event
    FOR EACH ROW EXECUTE FUNCTION trg_notify_control();

CREATE FUNCTION trg_notify_budget() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_old numeric;
    v_new numeric;
    v_name text := NEW.scope_kind || ' ' || NEW.scope_key || coalesce(' (' || NEW.category || ')', '');
    v_period text := coalesce(NEW.period_start::text, 'all');
BEGIN
    IF NEW.limit_usd > 0 THEN
        v_old := (OLD.reserved_usd + OLD.settled_usd) / NEW.limit_usd;
        v_new := (NEW.reserved_usd + NEW.settled_usd) / NEW.limit_usd;
        IF v_new >= 1 AND v_old < 1 THEN
            PERFORM notify_operation(NEW.environment, NULL, 'budget_reached', v_name,
                                     format('$%s of $%s reserved or spent',
                                            round(NEW.reserved_usd + NEW.settled_usd, 2),
                                            round(NEW.limit_usd, 2)),
                                     'budget:' || NEW.id || ':' || v_period || ':100',
                                     NULL, NULL, 'budgets');
        ELSIF v_new >= 0.8 AND v_old < 0.8 THEN
            PERFORM notify_operation(NEW.environment, NULL, 'budget_warning', v_name,
                                     format('$%s of $%s reserved or spent',
                                            round(NEW.reserved_usd + NEW.settled_usd, 2),
                                            round(NEW.limit_usd, 2)),
                                     'budget:' || NEW.id || ':' || v_period || ':80',
                                     NULL, NULL, 'budgets');
        END IF;
    END IF;
    IF NEW.overrun_usd > OLD.overrun_usd THEN
        PERFORM notify_operation(NEW.environment, NULL, 'budget_overrun', v_name,
                                 format('$%s more than reserved', round(NEW.overrun_usd - OLD.overrun_usd, 4)),
                                 'overrun:' || NEW.id || ':' || NEW.overrun_usd, NULL, NULL,
                                 'budgets');
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER budget_notify AFTER UPDATE OF reserved_usd, settled_usd, overrun_usd ON budget
    FOR EACH ROW EXECUTE FUNCTION trg_notify_budget();

-- Retention: drop notifications and events older than the given number of days.
-- Retention: drop notifications older than p_days that every person in p_operators has
-- read (or made themselves); unread ones stay until someone reads them.
CREATE FUNCTION notification_prune(p_days integer, p_operators text[]) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    n integer;
BEGIN
    IF p_days < 7 THEN
        RAISE EXCEPTION 'retention must be at least 7 days';
    END IF;
    DELETE FROM notification x
     WHERE x.updated_at < now() - make_interval(days => p_days)
       AND NOT EXISTS (
           SELECT 1 FROM unnest(p_operators) AS op(name)
            WHERE op.name IS DISTINCT FROM x.actor
              AND NOT EXISTS (SELECT 1 FROM notification_read r
                               WHERE r.notification_id = x.id AND r.operator = op.name
                                 AND r.read_at >= x.updated_at));
    GET DIAGNOSTICS n = ROW_COUNT;
    DELETE FROM content_event WHERE created_at < now() - make_interval(days => p_days);
    RETURN n;
END $$;

-- ---- access for the application role -------------------------------------------------

GRANT SELECT ON notification_kind, content_event, notification, notification_item TO factory_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON content_read, notification_read,
    notification_preference, notification_follow TO factory_app;
REVOKE ALL ON FUNCTION notification_add(environment_name, uuid, text, text, uuid, text, text,
    text, text, uuid, uuid, uuid, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION notification_prune(integer, text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION notification_prune(integer, text[]) TO factory_app;

ALTER TABLE content_event ENABLE ROW LEVEL SECURITY;
CREATE POLICY content_event_read ON content_event FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'catalog'));
ALTER TABLE content_read ENABLE ROW LEVEL SECURITY;
CREATE POLICY content_read_own ON content_read FOR ALL TO factory_app
    USING (business_id = app_current_business())
    WITH CHECK (business_id = app_current_business());
ALTER TABLE notification ENABLE ROW LEVEL SECURITY;
CREATE POLICY notification_read_policy ON notification FOR SELECT TO factory_app
    USING (business_id IS NULL OR app_can_read(business_id, 'catalog'));
-- Items are visible only through a notification the role may see.
ALTER TABLE notification_item ENABLE ROW LEVEL SECURITY;
CREATE POLICY notification_item_read ON notification_item FOR SELECT TO factory_app
    USING (EXISTS (SELECT 1 FROM notification n WHERE n.id = notification_id));
ALTER TABLE notification_follow ENABLE ROW LEVEL SECURITY;
CREATE POLICY notification_follow_own ON notification_follow FOR ALL TO factory_app
    USING (business_id = app_current_business())
    WITH CHECK (business_id = app_current_business());
