{{ config(materialized='view') }}

SELECT
    orders.order_id,
    orders.tenant_id,
    orders.customer_id,
    orders.status,
    orders.total_amount,
    orders.created_at,
    orders.updated_at
FROM {{ ref('stg_orders') }} AS orders
INNER JOIN {{ ref('stg_customers') }} AS customers
    ON orders.tenant_id = customers.tenant_id
   AND orders.customer_id = customers.customer_id
