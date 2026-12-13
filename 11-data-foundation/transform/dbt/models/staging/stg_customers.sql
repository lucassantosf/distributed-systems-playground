{{ config(materialized='view') }}

WITH customer_events AS (
    SELECT
        coalesce(
            toUInt64OrNull(JSONExtractRaw(raw_event, 'after', 'customer_id')),
            toUInt64OrNull(JSONExtractRaw(raw_event, 'before', 'customer_id'))
        ) AS customer_id,
        coalesce(
            nullIf(JSONExtractString(raw_event, 'after', 'tenant_id'), ''),
            JSONExtractString(raw_event, 'before', 'tenant_id')
        ) AS tenant_id,
        coalesce(
            nullIf(JSONExtractString(raw_event, 'after', 'display_name'), ''),
            JSONExtractString(raw_event, 'before', 'display_name')
        ) AS display_name,
        fromUnixTimestamp64Micro(
            toInt64(coalesce(
                toInt64OrNull(JSONExtractRaw(raw_event, 'after', 'created_at')),
                toInt64OrNull(JSONExtractRaw(raw_event, 'before', 'created_at'))
            )),
            'UTC'
        ) AS created_at,
        fromUnixTimestamp64Micro(
            toInt64(coalesce(
                toInt64OrNull(JSONExtractRaw(raw_event, 'after', 'updated_at')),
                toInt64OrNull(JSONExtractRaw(raw_event, 'before', 'updated_at'))
            )),
            'UTC'
        ) AS updated_at,
        operation = 'd' AS is_deleted,
        event_ts_ms,
        kafka_partition,
        kafka_offset
    FROM {{ ref('stg_cdc_events') }}
    WHERE source_table = 'customers'
),
ranked_customer_events AS (
    SELECT
        *,
        row_number() OVER (
            PARTITION BY customer_id
            ORDER BY event_ts_ms DESC, kafka_partition DESC, kafka_offset DESC
        ) AS event_rank
    FROM customer_events
    WHERE customer_id IS NOT NULL
)
SELECT
    customer_id,
    tenant_id,
    display_name,
    created_at,
    updated_at
FROM ranked_customer_events
WHERE event_rank = 1
  AND is_deleted = 0
