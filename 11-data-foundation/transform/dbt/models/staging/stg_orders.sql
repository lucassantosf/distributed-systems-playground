{{ config(materialized='view') }}

WITH order_events AS (
    SELECT
        coalesce(
            toUInt64OrNull(JSONExtractRaw(raw_event, 'after', 'order_id')),
            toUInt64OrNull(JSONExtractRaw(raw_event, 'before', 'order_id'))
        ) AS order_id,
        coalesce(
            toUInt64OrNull(JSONExtractRaw(raw_event, 'after', 'customer_id')),
            toUInt64OrNull(JSONExtractRaw(raw_event, 'before', 'customer_id'))
        ) AS customer_id,
        coalesce(
            nullIf(JSONExtractString(raw_event, 'after', 'tenant_id'), ''),
            JSONExtractString(raw_event, 'before', 'tenant_id')
        ) AS tenant_id,
        coalesce(
            nullIf(JSONExtractString(raw_event, 'after', 'status'), ''),
            JSONExtractString(raw_event, 'before', 'status')
        ) AS status,
        toDecimal64OrNull(
            coalesce(
                nullIf(JSONExtractString(raw_event, 'after', 'total_amount'), ''),
                JSONExtractString(raw_event, 'before', 'total_amount')
            ),
            2
        ) AS total_amount,
        parseDateTime64BestEffortOrNull(
            coalesce(
                nullIf(JSONExtractString(raw_event, 'after', 'created_at'), ''),
                JSONExtractString(raw_event, 'before', 'created_at')
            ),
            6,
            'UTC'
        ) AS created_at,
        parseDateTime64BestEffortOrNull(
            coalesce(
                nullIf(JSONExtractString(raw_event, 'after', 'updated_at'), ''),
                JSONExtractString(raw_event, 'before', 'updated_at')
            ),
            6,
            'UTC'
        ) AS updated_at,
        operation = 'd' AS is_deleted,
        event_ts_ms,
        kafka_partition,
        kafka_offset
    FROM {{ ref('stg_cdc_events') }}
    WHERE source_table = 'orders'
),
ranked_order_events AS (
    SELECT
        *,
        row_number() OVER (
            PARTITION BY order_id
            ORDER BY event_ts_ms DESC, kafka_partition DESC, kafka_offset DESC
        ) AS event_rank
    FROM order_events
    WHERE order_id IS NOT NULL
)
SELECT
    order_id,
    tenant_id,
    customer_id,
    status,
    total_amount,
    created_at,
    updated_at
FROM ranked_order_events
WHERE event_rank = 1
  AND is_deleted = 0
