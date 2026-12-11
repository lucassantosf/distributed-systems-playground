#!/usr/bin/env python3
"""Archive Kafka CDC records as immutable, compressed JSON Lines in MinIO."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import logging
import os
import signal
import threading
import time
from dataclasses import dataclass, field
from types import FrameType
from typing import Any, Protocol

import boto3
from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import ClientError
from confluent_kafka import Consumer, KafkaError, Message, TopicPartition


LOGGER = logging.getLogger("data_foundation.archiver")
TOPIC_ORIGINS = {
    "cdc.public.orders": "postgres",
    "cdc.foundation_source.customers": "mysql",
}
STOP_REQUESTED = threading.Event()


class S3ClientSettings(Protocol):
    endpoint_url: str
    access_key: str
    secret_key: str


@dataclass(frozen=True)
class Settings:
    bootstrap_servers: str
    group_id: str
    topics: tuple[str, ...]
    offset_reset: str
    endpoint_url: str
    bucket: str
    access_key: str
    secret_key: str
    max_batch_messages: int
    max_batch_bytes: int
    flush_interval_seconds: float

    @classmethod
    def from_environment(cls) -> Settings:
        topics = tuple(
            topic.strip()
            for topic in os.environ.get(
                "KAFKA_TOPICS",
                "cdc.public.orders,cdc.foundation_source.customers",
            ).split(",")
            if topic.strip()
        )
        if not topics:
            raise ValueError("KAFKA_TOPICS deve conter ao menos um tópico.")
        unknown_topics = sorted(set(topics) - TOPIC_ORIGINS.keys())
        if unknown_topics:
            raise ValueError(f"Tópicos sem origem configurada: {', '.join(unknown_topics)}.")

        return cls(
            bootstrap_servers=os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092"),
            group_id=os.environ.get("KAFKA_GROUP_ID", "foundation-minio-archiver"),
            topics=topics,
            offset_reset=os.environ.get("KAFKA_AUTO_OFFSET_RESET", "earliest"),
            endpoint_url=os.environ.get("MINIO_ENDPOINT_URL", "http://minio:9000"),
            bucket=os.environ.get("MINIO_BUCKET", "raw"),
            access_key=os.environ.get("MINIO_ROOT_USER", ""),
            secret_key=os.environ.get("MINIO_ROOT_PASSWORD", ""),
            max_batch_messages=positive_int("ARCHIVER_BATCH_MAX_MESSAGES", 500),
            max_batch_bytes=positive_int("ARCHIVER_BATCH_MAX_BYTES", 1_048_576),
            flush_interval_seconds=positive_float("ARCHIVER_FLUSH_INTERVAL_SECONDS", 5.0),
        )


@dataclass(frozen=True)
class ArchivedRecord:
    topic: str
    partition: int
    offset: int
    line: bytes


@dataclass
class PendingBatch:
    started_at: float
    records: list[ArchivedRecord] = field(default_factory=list)
    byte_count: int = 0


def positive_int(variable: str, default: int) -> int:
    value = int(os.environ.get(variable, str(default)))
    if value <= 0:
        raise ValueError(f"{variable} deve ser maior que zero.")
    return value


def positive_float(variable: str, default: float) -> float:
    value = float(os.environ.get(variable, str(default)))
    if value <= 0:
        raise ValueError(f"{variable} deve ser maior que zero.")
    return value


def decode_json(raw: bytes | None, field_name: str, topic: str, partition: int, offset: int) -> Any:
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(
            f"{field_name} não contém JSON válido em {topic}[{partition}] offset {offset}."
        ) from error


def serialize_record(message: Message) -> bytes:
    topic = message.topic()
    partition = message.partition()
    offset = message.offset()
    timestamp_type, timestamp_ms = message.timestamp()
    headers = [
        {
            "key": key,
            "value_base64": base64.b64encode(value).decode("ascii") if value is not None else None,
        }
        for key, value in (message.headers() or [])
    ]
    document = {
        "kafka": {
            "topic": topic,
            "partition": partition,
            "offset": offset,
            "timestamp_type": timestamp_type,
            "timestamp_ms": timestamp_ms if timestamp_ms >= 0 else None,
            "headers": headers,
        },
        "key": decode_json(message.key(), "key", topic, partition, offset),
        "value": decode_json(message.value(), "value", topic, partition, offset),
        "tombstone": message.value() is None,
    }
    return (
        json.dumps(document, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        + b"\n"
    )


def object_key(topic: str, partition: int, first_offset: int, last_offset: int) -> str:
    origin = TOPIC_ORIGINS[topic]
    return (
        f"{origin}/{topic}/partition={partition}/"
        f"offsets={first_offset}-{last_offset}.jsonl.gz"
    )


def client_error_status(error: ClientError) -> tuple[str, int | None]:
    response = error.response
    code = str(response.get("Error", {}).get("Code", ""))
    status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code, status if isinstance(status, int) else None


def existing_object_matches(
    s3: BaseClient,
    bucket: str,
    key: str,
    expected_body: bytes,
    expected_sha256: str,
) -> bool:
    try:
        metadata = s3.head_object(Bucket=bucket, Key=key)
    except ClientError as error:
        code, status = client_error_status(error)
        if code in {"NoSuchKey", "NotFound", "404"} or status == 404:
            return False
        raise

    if metadata.get("ContentLength") != len(expected_body):
        raise RuntimeError(f"O objeto s3://{bucket}/{key} já existe com tamanho diferente.")

    stored = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    actual_sha256 = hashlib.sha256(stored).hexdigest()
    if actual_sha256 != expected_sha256:
        raise RuntimeError(f"O objeto s3://{bucket}/{key} já existe com conteúdo diferente.")
    return True


def put_immutable_object(
    s3: BaseClient,
    bucket: str,
    key: str,
    body: bytes,
) -> str:
    digest = hashlib.sha256(body).hexdigest()
    if existing_object_matches(s3, bucket, key, body, digest):
        return "already_present"

    try:
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=body,
            ContentType="application/x-ndjson",
            ContentEncoding="gzip",
            Metadata={"sha256": digest},
            IfNoneMatch="*",
        )
    except ClientError as error:
        code, status = client_error_status(error)
        if code not in {"PreconditionFailed", "ConditionalRequestConflict", "412", "409"} and status not in {
            409,
            412,
        }:
            raise
        if not existing_object_matches(s3, bucket, key, body, digest):
            raise RuntimeError(f"Conflito ao criar s3://{bucket}/{key}, mas o objeto não foi encontrado.")
        return "already_present"
    return "created"


def create_s3_client(settings: S3ClientSettings) -> BaseClient:
    return boto3.client(
        "s3",
        endpoint_url=settings.endpoint_url,
        aws_access_key_id=settings.access_key,
        aws_secret_access_key=settings.secret_key,
        region_name="us-east-1",
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"max_attempts": 5, "mode": "standard"},
        ),
    )


def flush_batch(
    consumer: Consumer,
    s3: BaseClient,
    bucket: str,
    batch: PendingBatch,
) -> None:
    first = batch.records[0]
    last = batch.records[-1]
    key = object_key(first.topic, first.partition, first.offset, last.offset)
    jsonl = b"".join(record.line for record in batch.records)
    compressed = gzip.compress(jsonl, mtime=0)
    action = put_immutable_object(s3, bucket, key, compressed)

    committed = consumer.commit(
        offsets=[
            TopicPartition(
                first.topic,
                first.partition,
                last.offset + 1,
            )
        ],
        asynchronous=False,
    )
    if committed is None or any(partition.error is not None for partition in committed):
        raise RuntimeError(
            f"Falha ao confirmar o offset {last.offset + 1} de "
            f"{first.topic}[{first.partition}] após gravar s3://{bucket}/{key}."
        )

    LOGGER.info(
        "batch=%s topic=%s partition=%d offsets=%d-%d records=%d bytes=%d",
        action,
        first.topic,
        first.partition,
        first.offset,
        last.offset,
        len(batch.records),
        len(compressed),
    )


def should_flush(batch: PendingBatch, now: float, settings: Settings) -> bool:
    return (
        len(batch.records) >= settings.max_batch_messages
        or batch.byte_count >= settings.max_batch_bytes
        or now - batch.started_at >= settings.flush_interval_seconds
    )


def run(settings: Settings) -> None:
    s3 = create_s3_client(settings)
    s3.head_bucket(Bucket=settings.bucket)

    consumer = Consumer(
        {
            "bootstrap.servers": settings.bootstrap_servers,
            "group.id": settings.group_id,
            "enable.auto.commit": False,
            "enable.auto.offset.store": False,
            "auto.offset.reset": settings.offset_reset,
            "max.poll.interval.ms": 300_000,
        }
    )
    pending: dict[tuple[str, int], PendingBatch] = {}
    consumer.subscribe(list(settings.topics))
    LOGGER.info(
        "consuming topics=%s group=%s bucket=%s max_messages=%d max_bytes=%d flush_seconds=%s",
        ",".join(settings.topics),
        settings.group_id,
        settings.bucket,
        settings.max_batch_messages,
        settings.max_batch_bytes,
        settings.flush_interval_seconds,
    )

    try:
        while not STOP_REQUESTED.is_set():
            message = consumer.poll(1.0)
            if message is not None:
                error = message.error()
                if error is not None:
                    if error.code() == KafkaError._PARTITION_EOF:
                        continue
                    raise RuntimeError(f"Erro ao consumir Kafka: {error}")

                partition_key = (message.topic(), message.partition())
                batch = pending.setdefault(partition_key, PendingBatch(started_at=time.monotonic()))
                line = serialize_record(message)
                batch.records.append(
                    ArchivedRecord(
                        topic=message.topic(),
                        partition=message.partition(),
                        offset=message.offset(),
                        line=line,
                    )
                )
                batch.byte_count += len(line)

            now = time.monotonic()
            for partition_key, batch in list(pending.items()):
                if should_flush(batch, now, settings):
                    flush_batch(consumer, s3, settings.bucket, batch)
                    del pending[partition_key]

        for partition_key, batch in list(pending.items()):
            flush_batch(consumer, s3, settings.bucket, batch)
            del pending[partition_key]
    finally:
        consumer.close()


def main() -> int:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        settings = Settings.from_environment()
        if not settings.access_key or not settings.secret_key:
            raise ValueError("MINIO_ROOT_USER e MINIO_ROOT_PASSWORD precisam estar configuradas.")
        signal.signal(signal.SIGTERM, request_stop)
        signal.signal(signal.SIGINT, request_stop)
        run(settings)
    except Exception:
        LOGGER.exception("O arquivador foi encerrado por falha.")
        return 1
    return 0


def request_stop(_signum: int, _frame: FrameType | None) -> None:
    del _signum, _frame
    STOP_REQUESTED.set()


if __name__ == "__main__":
    raise SystemExit(main())
