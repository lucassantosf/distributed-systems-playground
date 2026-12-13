{{ config(materialized='table', schema='published') }}

SELECT
    tenant_id,
    toDate(created_at) AS order_day,
    count() AS paid_order_count,
    sum(total_amount) AS paid_order_amount
FROM {{ ref('business_orders') }}
WHERE status = 'paid'
GROUP BY
    tenant_id,
    order_day
