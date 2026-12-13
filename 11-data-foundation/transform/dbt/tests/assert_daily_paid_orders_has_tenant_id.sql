SELECT
    tenant_id,
    order_day
FROM {{ ref('daily_paid_orders') }}
WHERE tenant_id IS NULL
   OR trimBoth(tenant_id) = ''
