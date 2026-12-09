-- 0003: row-level security for business-scoped data (ADR 0015; acceptance T-01, T-02)
--
-- The application connects (or SET ROLE) as factory_app, which is subject to RLS.
-- The current business is set per transaction:  SET LOCAL app.business_id = '<uuid>'.
-- Without it, factory_app sees no business-scoped rows.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'factory_app') THEN
        CREATE ROLE factory_app NOLOGIN;
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO factory_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO factory_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO factory_app;

CREATE FUNCTION app_current_business() RETURNS uuid
LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('app.business_id', true), '')::uuid
$$;

-- True when the current business owns `owner`, or holds an active grant for `category` from it.
CREATE FUNCTION app_can_read(owner uuid, category text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
    SELECT owner = app_current_business()
        OR EXISTS (
            SELECT 1 FROM sharing_grant g
            WHERE g.source_business_id = owner
              AND g.target_business_id = app_current_business()
              AND g.revoked_at IS NULL
              AND category = ANY (g.categories)
        )
$$;
REVOKE ALL ON FUNCTION app_can_read(uuid, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app_can_read(uuid, text) TO factory_app;

ALTER TABLE brand ENABLE ROW LEVEL SECURITY;
CREATE POLICY brand_read ON brand FOR SELECT TO factory_app
    USING (app_can_read(business_id, 'brands'));
CREATE POLICY brand_write ON brand FOR INSERT TO factory_app
    WITH CHECK (business_id = app_current_business());
CREATE POLICY brand_update ON brand FOR UPDATE TO factory_app
    USING (business_id = app_current_business())
    WITH CHECK (business_id = app_current_business());

-- Grants are visible to the two businesses involved; only the owner workspace role creates them.
ALTER TABLE sharing_grant ENABLE ROW LEVEL SECURITY;
CREATE POLICY sharing_grant_read ON sharing_grant FOR SELECT TO factory_app
    USING (app_current_business() IN (source_business_id, target_business_id));
REVOKE INSERT, UPDATE, DELETE ON sharing_grant FROM factory_app;

-- Moves happen only through move_brand(), which records the event (T-03).
REVOKE UPDATE ON brand_move FROM factory_app;
REVOKE DELETE ON brand_move FROM factory_app;
