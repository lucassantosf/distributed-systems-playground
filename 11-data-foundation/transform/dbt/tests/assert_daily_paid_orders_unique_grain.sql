SELECT
    tenant_id,
    order_day,
    count() AS duplicate_rows
FROM {{ ref('daily_paid_orders') }}
GROUP BY
    tenant_id,
    order_day
HAVING count() > 1
