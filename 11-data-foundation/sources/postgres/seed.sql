INSERT INTO orders (
    order_id,
    tenant_id,
    customer_id,
    status,
    total_amount,
    created_at,
    updated_at
)
VALUES
    (5001, 'tenant-alpha', 1001, 'paid', 149.90, '2026-02-01 10:00:00+00', '2026-02-01 10:30:00+00'),
    (5002, 'tenant-alpha', 1001, 'pending', 75.00, '2026-02-02 11:00:00+00', '2026-02-02 11:00:00+00'),
    (5003, 'tenant-alpha', 1002, 'paid', 220.50, '2026-02-02 13:15:00+00', '2026-02-02 13:45:00+00'),
    (5004, 'tenant-beta', 2001, 'pending', 39.99, '2026-02-03 09:20:00+00', '2026-02-03 09:20:00+00'),
    (5005, 'tenant-beta', 2001, 'paid', 510.00, '2026-02-03 15:10:00+00', '2026-02-03 16:00:00+00'),
    (5006, 'tenant-beta', 2002, 'paid', 89.95, '2026-02-04 12:00:00+00', '2026-02-04 12:15:00+00')
ON CONFLICT (order_id) DO UPDATE SET
    tenant_id = EXCLUDED.tenant_id,
    customer_id = EXCLUDED.customer_id,
    status = EXCLUDED.status,
    total_amount = EXCLUDED.total_amount,
    created_at = EXCLUDED.created_at,
    updated_at = EXCLUDED.updated_at;
