CREATE DATABASE IF NOT EXISTS replay;

CREATE TABLE IF NOT EXISTS replay.cdc_events
(
    replay_target LowCardinality(String),
    kafka_topic LowCardinality(String),
    kafka_partition UInt32,
    kafka_offset UInt64,
    kafka_key Nullable(String),
    raw_event Nullable(String),
    is_tombstone UInt8,
    replayed_at DateTime64(3, 'UTC') DEFAULT now64(3, 'UTC')
)
ENGINE = ReplacingMergeTree(replayed_at)
ORDER BY (replay_target, kafka_topic, kafka_partition, kafka_offset);

CREATE TABLE IF NOT EXISTS replay.processed_objects
(
    replay_target LowCardinality(String),
    object_key String,
    event_count UInt64,
    processed_at DateTime64(3, 'UTC') DEFAULT now64(3, 'UTC')
)
ENGINE = ReplacingMergeTree(processed_at)
ORDER BY (replay_target, object_key);
