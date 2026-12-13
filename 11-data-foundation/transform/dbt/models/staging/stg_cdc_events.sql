{{ config(materialized='ephemeral') }}

{% set source_database = env_var('DBT_SOURCE_DATABASE', 'raw') %}
{% if source_database not in ['raw', 'replay'] %}
  {{ exceptions.raise_compiler_error("DBT_SOURCE_DATABASE must be 'raw' or 'replay'.") }}
{% endif %}

{% set replay_target = env_var('DBT_REPLAY_TARGET', 'sandbox') | replace("'", "''") %}

WITH source_events AS (
    SELECT
        kafka_topic,
        kafka_partition,
        kafka_offset,
        raw_event
    FROM {{ source('cdc', 'cdc_events') }}
    WHERE raw_event IS NOT NULL
    {% if source_database == 'replay' %}
      AND replay_target = '{{ replay_target }}'
      AND is_tombstone = 0
    {% endif %}
),
parsed_events AS (
    SELECT
        kafka_topic,
        kafka_partition,
        kafka_offset,
        raw_event,
        JSONExtractString(raw_event, 'op') AS operation,
        if(
            JSONExtractInt(raw_event, 'source', 'ts_ms') > 0,
            toUInt64(JSONExtractInt(raw_event, 'source', 'ts_ms')),
            toUInt64(JSONExtractInt(raw_event, 'ts_ms'))
        ) AS event_ts_ms
    FROM source_events
    WHERE kafka_topic IN (
        'cdc.foundation_source.customers',
        'cdc.public.orders'
    )
)
SELECT
    kafka_topic,
    multiIf(
        kafka_topic = 'cdc.foundation_source.customers', 'customers',
        kafka_topic = 'cdc.public.orders', 'orders',
        ''
    ) AS source_table,
    kafka_partition,
    kafka_offset,
    operation,
    event_ts_ms,
    raw_event
FROM parsed_events
WHERE operation IN ('r', 'c', 'u', 'd')
