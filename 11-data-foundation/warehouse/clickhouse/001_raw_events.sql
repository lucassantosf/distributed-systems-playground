CREATE DATABASE IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.cdc_events
(
    kafka_topic LowCardinality(String),
    kafka_partition UInt32,
    kafka_offset UInt64,
    ingested_at DateTime64(3, 'UTC') DEFAULT now64(3, 'UTC'),
    raw_event String
)
ENGINE = MergeTree
ORDER BY (kafka_topic, kafka_partition, kafka_offset, ingested_at);
