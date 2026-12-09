\getenv cdc_user POSTGRES_CDC_USER
\getenv cdc_password POSTGRES_CDC_PASSWORD
\getenv database POSTGRES_DB

SELECT format(
    'CREATE ROLE %I WITH LOGIN REPLICATION PASSWORD %L',
    :'cdc_user',
    :'cdc_password'
)
WHERE NOT EXISTS (
    SELECT 1
    FROM pg_roles
    WHERE rolname = :'cdc_user'
)
\gexec

ALTER ROLE :"cdc_user"
    WITH LOGIN REPLICATION PASSWORD :'cdc_password';

GRANT CONNECT ON DATABASE :"database" TO :"cdc_user";
GRANT USAGE ON SCHEMA public TO :"cdc_user";
GRANT SELECT ON TABLE public.orders TO :"cdc_user";

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_publication
        WHERE pubname = 'foundation_orders_publication'
    ) THEN
        CREATE PUBLICATION foundation_orders_publication
            FOR TABLE public.orders;
    END IF;
END
$$;
