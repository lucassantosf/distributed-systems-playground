CREATE TABLE IF NOT EXISTS raw.kafka_cdc_events
(
    raw_event String
)
ENGINE = Kafka
SETTINGS
    kafka_broker_list = 'kafka:9092',
    kafka_topic_list = 'cdc.public.orders,cdc.foundation_source.customers',
    kafka_group_name = 'foundation-clickhouse-raw',
    kafka_format = 'JSONAsString',
    kafka_num_consumers = 1;

CREATE MATERIALIZED VIEW IF NOT EXISTS raw.kafka_cdc_events_mv
TO raw.cdc_events
AS
SELECT
    _topic AS kafka_topic,
    _partition AS kafka_partition,
    _offset AS kafka_offset,
    raw_event
FROM raw.kafka_cdc_events;
