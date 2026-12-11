#!/usr/bin/env python3
"""Replay selected immutable MinIO objects into an isolated ClickHouse target."""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from dataclasses import dataclass
from typing import Any, Protocol, Sequence

import clickhouse_connect
from botocore.exceptions import ClientError
from clickhouse_connect.driver.exceptions import ClickHouseError

from archiver import create_s3_client
from inspect_archive import (
    ArchiveValidationError,
    ObjectPath,
    parse_object_path,
    read_object_records,
)


LOGGER = logging.getLogger("data_foundation.archive_replay")
TARGET_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
EVENT_COLUMNS = [
    "replay_target",
    "kafka_topic",
    "kafka_partition",
    "kafka_offset",
    "kafka_key",
    "raw_event",
    "is_tombstone",
]


class ClickHouseClient(Protocol):
    def query(
        self,
        query: str,
        parameters: dict[str, Any] | None = None,
    ) -> Any: ...

    def insert(
        self,
        table: str,
        data: Sequence[Sequence[Any]],
        column_names: Sequence[str] | None = None,
    ) -> Any: ...


class ReplayConflictError(RuntimeError):
    """Raised when an existing Kafka offset has different replay content."""


@dataclass(frozen=True)
class ReplaySettings:
    bucket: str
    endpoint_url: str
    access_key: str
    secret_key: str
    clickhouse_host: str
    clickhouse_port: int
    clickhouse_user: str
    clickhouse_password: str

    @classmethod
    def from_environment(cls) -> ReplaySettings:
        return cls(
            bucket=os.environ.get("MINIO_BUCKET", "raw"),
            endpoint_url=os.environ.get("MINIO_ENDPOINT_URL", "http://minio:9000"),
            access_key=os.environ.get("MINIO_ROOT_USER", ""),
            secret_key=os.environ.get("MINIO_ROOT_PASSWORD", ""),
            clickhouse_host=os.environ.get("CLICKHOUSE_HOST", "clickhouse"),
            clickhouse_port=int(os.environ.get("CLICKHOUSE_PORT", "8123")),
            clickhouse_user=os.environ.get("CLICKHOUSE_USER", "foundation"),
            clickhouse_password=os.environ.get(
                "CLICKHOUSE_PASSWORD",
                "foundation_local_only",
            ),
        )


@dataclass(frozen=True)
class ReplayResult:
    object_key: str
    status: str
    event_count: int
    inserted_count: int = 0
    existing_count: int = 0


def validate_target(target: str) -> str:
    if TARGET_PATTERN.fullmatch(target) is None:
        raise ValueError(
            "TARGET deve começar com letra ou número e conter somente "
            "letras, números, ponto, hífen ou sublinhado (máximo 64 caracteres)."
        )
    return target


def json_value(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def object_is_processed(
    client: ClickHouseClient,
    target: str,
    object_key: str,
) -> bool:
    result = client.query(
        """
        SELECT object_key
        FROM replay.processed_objects FINAL
        WHERE replay_target = {target:String}
          AND object_key = {object_key:String}
        LIMIT 1
        """,
        parameters={"target": target, "object_key": object_key},
    )
    return bool(result.result_rows)


def existing_events(
    client: ClickHouseClient,
    target: str,
    path: ObjectPath,
) -> dict[int, tuple[str | None, str | None, int]]:
    result = client.query(
        """
        SELECT kafka_offset, kafka_key, raw_event, is_tombstone
        FROM replay.cdc_events FINAL
        WHERE replay_target = {target:String}
          AND kafka_topic = {topic:String}
          AND kafka_partition = {partition:UInt32}
          AND kafka_offset BETWEEN {offset_start:UInt64} AND {offset_end:UInt64}
        """,
        parameters={
            "target": target,
            "topic": path.topic,
            "partition": path.partition,
            "offset_start": path.offset_start,
            "offset_end": path.offset_end,
        },
    )
    return {
        int(offset): (key, value, int(tombstone))
        for offset, key, value, tombstone in result.result_rows
    }


def replay_object(
    s3: Any,
    client: ClickHouseClient,
    bucket: str,
    target: str,
    object_key: str,
) -> ReplayResult:
    path = parse_object_path(object_key)
    if object_is_processed(client, target, object_key):
        return ReplayResult(object_key, "already_processed", event_count=0)

    path, records = read_object_records(s3, bucket, object_key)
    existing = existing_events(client, target, path)
    rows_to_insert: list[tuple[Any, ...]] = []

    for record, offset, _ in records:
        archived_key = json_value(record["key"])
        raw_event = json_value(record["value"])
        tombstone = int(record["tombstone"])
        existing_record = existing.get(offset)
        expected_record = (archived_key, raw_event, tombstone)

        if existing_record is not None:
            if existing_record != expected_record:
                raise ReplayConflictError(
                    f"Conteúdo diferente já existe para {path.topic}"
                    f"[{path.partition}] offset {offset}, target {target}."
                )
            continue

        rows_to_insert.append(
            (
                target,
                path.topic,
                path.partition,
                offset,
                archived_key,
                raw_event,
                tombstone,
            )
        )

    if rows_to_insert:
        client.insert(
            "replay.cdc_events",
            rows_to_insert,
            column_names=EVENT_COLUMNS,
        )

    client.insert(
        "replay.processed_objects",
        [[target, object_key, len(records)]],
        column_names=["replay_target", "object_key", "event_count"],
    )
    return ReplayResult(
        object_key,
        "processed",
        event_count=len(records),
        inserted_count=len(rows_to_insert),
        existing_count=len(records) - len(rows_to_insert),
    )


def create_clickhouse_client(
    settings: ReplaySettings,
) -> clickhouse_connect.driver.client.Client:
    return clickhouse_connect.get_client(
        host=settings.clickhouse_host,
        port=settings.clickhouse_port,
        username=settings.clickhouse_user,
        password=settings.clickhouse_password,
        database="default",
        connect_timeout=10,
        send_receive_timeout=60,
    )


def print_json_line(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        default="sandbox",
        help="Namespace isolado para este replay (padrão: sandbox).",
    )
    parser.add_argument(
        "--object",
        dest="objects",
        action="append",
        required=True,
        help="Chave exata de um objeto .jsonl.gz no bucket MinIO; pode ser repetido.",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        target = validate_target(args.target)
        if len(set(args.objects)) != len(args.objects):
            raise ValueError("A lista de objetos contém chaves repetidas.")
        for object_key in args.objects:
            parse_object_path(object_key)

        settings = ReplaySettings.from_environment()
        s3 = create_s3_client(settings)
        client = create_clickhouse_client(settings)
        try:
            results = [
                replay_object(s3, client, settings.bucket, target, object_key)
                for object_key in args.objects
            ]
        finally:
            client.close()

        inserted = 0
        skipped = 0
        total_events = 0
        for result in results:
            print_json_line(
                {
                    "target": target,
                    "object": result.object_key,
                    "status": result.status,
                    "events": result.event_count,
                    "inserted": result.inserted_count,
                    "already_present": result.existing_count,
                }
            )
            inserted += result.inserted_count
            total_events += result.event_count
            skipped += result.status == "already_processed"

        print_json_line(
            {
                "summary": True,
                "target": target,
                "objects": len(results),
                "events": total_events,
                "inserted": inserted,
                "already_processed_objects": skipped,
            }
        )
    except (
        ArchiveValidationError,
        ClientError,
        ClickHouseError,
        OSError,
        ReplayConflictError,
        ValueError,
    ) as error:
        print(f"Erro no replay: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
