INSERT INTO customers (
    customer_id,
    tenant_id,
    display_name,
    email,
    created_at,
    updated_at
)
VALUES
    (1001, 'tenant-alpha', 'Cliente Alpha Um', 'customer-1001@example.invalid', '2026-01-10 09:00:00.000000', '2026-01-10 09:00:00.000000'),
    (1002, 'tenant-alpha', 'Cliente Alpha Dois', 'customer-1002@example.invalid', '2026-01-11 09:00:00.000000', '2026-01-11 09:00:00.000000'),
    (2001, 'tenant-beta', 'Cliente Beta Um', 'customer-2001@example.invalid', '2026-01-12 09:00:00.000000', '2026-01-12 09:00:00.000000'),
    (2002, 'tenant-beta', 'Cliente Beta Dois', 'customer-2002@example.invalid', '2026-01-13 09:00:00.000000', '2026-01-13 09:00:00.000000')
AS incoming
ON DUPLICATE KEY UPDATE
    tenant_id = incoming.tenant_id,
    display_name = incoming.display_name,
    email = incoming.email,
    created_at = incoming.created_at,
    updated_at = incoming.updated_at;
