#!/usr/bin/env python3
"""List, read, summarize, and validate immutable CDC objects in MinIO."""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import logging
import re
import sys
import zlib
from dataclasses import dataclass, field
from typing import Any, Iterator

from botocore.client import BaseClient
from botocore.exceptions import ClientError

from archiver import TOPIC_ORIGINS, Settings, create_s3_client


LOGGER = logging.getLogger("data_foundation.archive_inspector")
PARTITION_PATH = re.compile(r"partition=(\d+)\Z")
OFFSETS_PATH = re.compile(r"offsets=(\d+)-(\d+)\.jsonl\.gz\Z")


class ArchiveValidationError(ValueError):
    """Raised when an object violates the archive path or record format."""


@dataclass(frozen=True)
class ObjectPath:
    key: str
    origin: str
    topic: str
    partition: int
    offset_start: int
    offset_end: int


@dataclass
class ObjectSummary:
    path: ObjectPath
    records: int = 0
    operations: dict[str, int] = field(default_factory=dict)
    first_record_offset: int | None = None
    last_record_offset: int | None = None


def parse_object_path(key: str) -> ObjectPath:
    parts = key.split("/")
    if len(parts) != 4:
        raise ArchiveValidationError(f"Caminho de objeto fora do padrão: {key}")

    origin, topic, partition_segment, offsets_segment = parts
    partition_match = PARTITION_PATH.fullmatch(partition_segment)
    offsets_match = OFFSETS_PATH.fullmatch(offsets_segment)
    if partition_match is None or offsets_match is None:
        raise ArchiveValidationError(f"Caminho de objeto fora do padrão: {key}")
    if TOPIC_ORIGINS.get(topic) != origin:
        raise ArchiveValidationError(f"A origem do tópico não corresponde ao caminho: {key}")

    offset_start, offset_end = map(int, offsets_match.groups())
    if offset_start > offset_end:
        raise ArchiveValidationError(f"A faixa de offsets é inválida: {key}")

    return ObjectPath(
        key=key,
        origin=origin,
        topic=topic,
        partition=int(partition_match.group(1)),
        offset_start=offset_start,
        offset_end=offset_end,
    )


def object_keys(s3: BaseClient, bucket: str) -> Iterator[tuple[str, int]]:
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket):
        for item in page.get("Contents", []):
            key = item.get("Key")
            size = item.get("Size")
            if isinstance(key, str) and isinstance(size, int):
                yield key, size


def validate_record(record: Any, path: ObjectPath, line_number: int) -> tuple[int, str]:
    location = f"{path.key}, linha {line_number}"
    if not isinstance(record, dict):
        raise ArchiveValidationError(f"Cada linha deve ser um objeto JSON: {location}")

    required_fields = {"kafka", "key", "value", "tombstone"}
    if not required_fields.issubset(record):
        missing = ", ".join(sorted(required_fields - record.keys()))
        raise ArchiveValidationError(f"Campos ausentes ({missing}): {location}")

    kafka = record["kafka"]
    if not isinstance(kafka, dict):
        raise ArchiveValidationError(f"Metadados Kafka inválidos: {location}")
    required_metadata = {
        "topic",
        "partition",
        "offset",
        "timestamp_type",
        "timestamp_ms",
        "headers",
    }
    if not required_metadata.issubset(kafka):
        missing = ", ".join(sorted(required_metadata - kafka.keys()))
        raise ArchiveValidationError(f"Metadados Kafka ausentes ({missing}): {location}")

    topic = kafka["topic"]
    partition = kafka["partition"]
    offset = kafka["offset"]
    if topic != path.topic or type(partition) is not int or partition != path.partition:
        raise ArchiveValidationError(f"Tópico/partição não correspondem ao caminho: {location}")
    if type(offset) is not int or not path.offset_start <= offset <= path.offset_end:
        raise ArchiveValidationError(f"Offset fora da faixa indicada no caminho: {location}")
    if type(kafka["timestamp_type"]) is not int:
        raise ArchiveValidationError(f"Tipo de timestamp inválido: {location}")
    if kafka["timestamp_ms"] is not None and type(kafka["timestamp_ms"]) is not int:
        raise ArchiveValidationError(f"Timestamp inválido: {location}")

    headers = kafka["headers"]
    if not isinstance(headers, list):
        raise ArchiveValidationError(f"Headers Kafka inválidos: {location}")
    for header in headers:
        if (
            not isinstance(header, dict)
            or not isinstance(header.get("key"), str)
            or "value_base64" not in header
        ):
            raise ArchiveValidationError(f"Header Kafka inválido: {location}")
        encoded_value = header.get("value_base64")
        if encoded_value is not None:
            if not isinstance(encoded_value, str):
                raise ArchiveValidationError(f"Valor de header inválido: {location}")
            try:
                base64.b64decode(encoded_value, validate=True)
            except ValueError as error:
                raise ArchiveValidationError(f"Header não contém Base64 válido: {location}") from error

    tombstone = record["tombstone"]
    value = record["value"]
    if not isinstance(tombstone, bool) or tombstone != (value is None):
        raise ArchiveValidationError(f"Indicador de tombstone não corresponde ao valor: {location}")
    if value is not None and not isinstance(value, dict):
        raise ArchiveValidationError(f"Envelope CDC inválido: {location}")
    if tombstone and record["key"] is None:
        raise ArchiveValidationError(f"Tombstone sem chave Kafka: {location}")

    operation = "tombstone" if tombstone else value.get("op", "unknown")
    if not isinstance(operation, str):
        raise ArchiveValidationError(f"Operação CDC inválida: {location}")
    return offset, operation


def read_object_records(
    s3: BaseClient,
    bucket: str,
    key: str,
) -> tuple[ObjectPath, list[tuple[dict[str, Any], int, str]]]:
    path = parse_object_path(key)
    response = s3.get_object(Bucket=bucket, Key=key)
    body = response["Body"]
    records: list[tuple[dict[str, Any], int, str]] = []
    previous_offset: int | None = None

    try:
        with gzip.GzipFile(fileobj=body, mode="rb") as archive:
            for line_number, line in enumerate(archive, start=1):
                if not line.strip():
                    raise ArchiveValidationError(f"Linha JSON vazia: {key}, linha {line_number}")
                try:
                    record = json.loads(line)
                except (UnicodeDecodeError, json.JSONDecodeError) as error:
                    raise ArchiveValidationError(
                        f"JSON inválido: {key}, linha {line_number}"
                    ) from error

                offset, operation = validate_record(record, path, line_number)
                if previous_offset is not None and offset <= previous_offset:
                    raise ArchiveValidationError(f"Offsets não crescem no objeto: {key}")
                previous_offset = offset
                records.append((record, offset, operation))
    except (gzip.BadGzipFile, EOFError, OSError, zlib.error) as error:
        raise ArchiveValidationError(f"Falha ao descomprimir {key}: {error}") from error
    finally:
        body.close()

    if not records:
        raise ArchiveValidationError(f"O objeto não contém eventos: {key}")
    if (
        records[0][1] != path.offset_start
        or records[-1][1] != path.offset_end
    ):
        raise ArchiveValidationError(f"Offsets do conteúdo não correspondem ao caminho: {key}")
    return path, records


def validate_object(s3: BaseClient, bucket: str, key: str) -> ObjectSummary:
    path, records = read_object_records(s3, bucket, key)
    summary = ObjectSummary(
        path=path,
        records=len(records),
        first_record_offset=records[0][1],
        last_record_offset=records[-1][1],
    )
    for _, _, operation in records:
        summary.operations[operation] = summary.operations.get(operation, 0) + 1
    return summary


def summary_rows(summary: ObjectSummary) -> list[dict[str, Any]]:
    return [
        {
            "origin": summary.path.origin,
            "topic": summary.path.topic,
            "partition": summary.path.partition,
            "offset_start": summary.path.offset_start,
            "offset_end": summary.path.offset_end,
            "operation": operation,
            "count": count,
            "object": summary.path.key,
        }
        for operation, count in sorted(summary.operations.items())
    ]


def print_json_line(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="Listar objetos do bucket.")

    read_parser = commands.add_parser("read", help="Descomprimir e exibir um objeto.")
    read_parser.add_argument("object_key", help="Chave do objeto dentro do bucket raw.")

    commands.add_parser("report", help="Contar eventos por origem, offsets e operação.")
    commands.add_parser("validate", help="Validar objetos gzip, JSON Lines e metadados.")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        settings = Settings.from_environment()
        s3 = create_s3_client(settings)

        if args.command == "list":
            for key, size in object_keys(s3, settings.bucket):
                print_json_line({"bucket": settings.bucket, "object": key, "size_bytes": size})
            return 0

        if args.command == "read":
            path = parse_object_path(args.object_key)
            response = s3.get_object(Bucket=settings.bucket, Key=path.key)
            body = response["Body"]
            try:
                with gzip.GzipFile(fileobj=body, mode="rb") as archive:
                    for chunk in iter(lambda: archive.read(64 * 1024), b""):
                        sys.stdout.buffer.write(chunk)
            finally:
                body.close()
            return 0

        archive_count = 0
        failures = 0
        validated_objects = 0
        total_records = 0
        for key, _ in object_keys(s3, settings.bucket):
            if not key.endswith(".jsonl.gz"):
                continue
            archive_count += 1
            try:
                summary = validate_object(s3, settings.bucket, key)
            except (ArchiveValidationError, ClientError) as error:
                print(f"ERRO {key}: {error}", file=sys.stderr)
                failures += 1
                continue

            validated_objects += 1
            total_records += summary.records
            if args.command == "report":
                for row in summary_rows(summary):
                    print_json_line(row)
            else:
                print(f"PASS {key}: {summary.records} eventos")

        if archive_count == 0:
            raise ArchiveValidationError(
                f"Nenhum objeto .jsonl.gz encontrado no bucket {settings.bucket}."
            )
        if failures:
            print(
                f"Falha: {failures} objeto(s) inválido(s); "
                f"{validated_objects} objeto(s) válido(s), {total_records} evento(s).",
                file=sys.stderr,
            )
            return 1

        if args.command == "report":
            print_json_line(
                {
                    "summary": True,
                    "objects": validated_objects,
                    "events": total_records,
                }
            )
        else:
            print(
                f"PASS: {validated_objects} objetos válidos, "
                f"{total_records} eventos JSON Lines."
            )
    except (ArchiveValidationError, ClientError, EOFError, OSError, ValueError, zlib.error) as error:
        print(f"Erro: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
