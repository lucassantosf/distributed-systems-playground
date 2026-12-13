SELECT
    orders.tenant_id,
    orders.order_id,
    orders.customer_id
FROM {{ ref('stg_orders') }} AS orders
LEFT JOIN {{ ref('stg_customers') }} AS customers
    ON orders.tenant_id = customers.tenant_id
   AND orders.customer_id = customers.customer_id
WHERE customers.customer_id IS NULL
