#!/usr/bin/env python3
"""Validate the local data foundation flow using only the deterministic seed rows."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_NAME = os.environ.get("PROJECT_NAME", "data-foundation")
ENV_FILE = Path(os.environ.get("ENV_FILE", ".env"))
if not ENV_FILE.is_absolute():
    ENV_FILE = PROJECT_ROOT / ENV_FILE

CUSTOMER_TOPIC = "cdc.foundation_source.customers"
ORDER_TOPIC = "cdc.public.orders"
CUSTOMERS = {1001: "tenant-alpha", 1002: "tenant-alpha", 2001: "tenant-beta", 2002: "tenant-beta"}
ORDERS = {
    5001: ("tenant-alpha", "paid", Decimal("149.90")),
    5002: ("tenant-alpha", "pending", Decimal("75.00")),
    5003: ("tenant-alpha", "paid", Decimal("220.50")),
    5004: ("tenant-beta", "pending", Decimal("39.99")),
    5005: ("tenant-beta", "paid", Decimal("510.00")),
    5006: ("tenant-beta", "paid", Decimal("89.95")),
}
BASELINE_METRICS = {
    ("tenant-alpha", "2026-02-01"): (1, Decimal("149.90")),
    ("tenant-alpha", "2026-02-02"): (1, Decimal("220.50")),
    ("tenant-beta", "2026-02-03"): (1, Decimal("510.00")),
    ("tenant-beta", "2026-02-04"): (1, Decimal("89.95")),
}
UPDATED_METRICS = {
    **BASELINE_METRICS,
    ("tenant-alpha", "2026-02-02"): (2, Decimal("295.50")),
}
SEED_ORDER_ID = 5002
WAIT_TIMEOUT_SECONDS = 120
WAIT_INTERVAL_SECONDS = 2
TIMESTAMP_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6}\Z")


class ValidationError(RuntimeError):
    """Raised when an E2E contract is not satisfied."""


@dataclass
class Evidence:
    kafka_events: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    archive_snapshot_ids: dict[str, set[int]] = field(default_factory=dict)
    archive_contains_email: bool = False
    archive_checked: bool = False
    clickhouse_events: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    clickhouse_contains_email: bool = False
    clickhouse_checked: bool = False
    original_order_updated_at: str = ""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValidationError(message)


def compose_command(profile: str | None = None) -> list[str]:
    command = [
        "docker",
        "compose",
        "-p",
        PROJECT_NAME,
        "--env-file",
        str(ENV_FILE),
    ]
    if profile:
        command.extend(["--profile", profile])
    return command


def run_command(
    command: list[str],
    *,
    input_text: str | None = None,
    env: dict[str, str] | None = None,
    timeout: int = 60,
) -> str:
    try:
        result = subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            input=input_text,
            check=False,
            capture_output=True,
            text=True,
            env=env,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValidationError(f"Falha ao executar {command[0]}: {error}") from error

    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        if len(detail) > 4000:
            detail = detail[-4000:]
        raise ValidationError(
            f"Comando terminou com código {result.returncode}: "
            f"{detail or 'sem detalhes'}"
        )
    return result.stdout


def query_mysql(sql: str) -> list[str]:
    command = compose_command() + [
        "exec",
        "-T",
        "mysql",
        "sh",
        "-ec",
        'MYSQL_PWD="$MYSQL_PASSWORD" exec mysql --batch --skip-column-names '
        '--user="$MYSQL_USER" --database="$MYSQL_DATABASE"',
    ]
    output = run_command(command, input_text=sql)
    return [line.replace("\t", "|") for line in output.splitlines() if line]


def query_postgres(sql: str) -> list[str]:
    command = compose_command() + [
        "exec",
        "-T",
        "postgres",
        "sh",
        "-ec",
        'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -X -v ON_ERROR_STOP=1 '
        '--username="$POSTGRES_USER" --dbname="$POSTGRES_DB" '
        '--tuples-only --no-align --field-separator="|"',
    ]
    output = run_command(command, input_text=sql)
    return [line.strip() for line in output.splitlines() if line.strip()]


def execute_postgres(sql: str) -> list[str]:
    command = compose_command() + [
        "exec",
        "-T",
        "postgres",
        "sh",
        "-ec",
        'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -X -v ON_ERROR_STOP=1 '
        '--username="$POSTGRES_USER" --dbname="$POSTGRES_DB" '
        '--tuples-only --no-align --quiet',
    ]
    output = run_command(command, input_text=sql)
    return [line.strip() for line in output.splitlines() if line.strip()]


def clickhouse_query(
    sql: str,
    *,
    format_name: str = "JSONEachRow",
    username_variable: str = "CLICKHOUSE_USER",
    password_variable: str = "CLICKHOUSE_PASSWORD",
) -> str:
    require(
        re.fullmatch(r"[A-Z][A-Z0-9_]*", username_variable) is not None
        and re.fullmatch(r"[A-Z][A-Z0-9_]*", password_variable) is not None,
        "Nome de variável de credencial inválido.",
    )
    shell_command = (
        f'exec clickhouse-client --user "${username_variable}" '
        f'--password "${password_variable}" --format {format_name} --query "$1"'
    )
    command = compose_command() + [
        "exec",
        "-T",
        "clickhouse",
        "sh",
        "-ec",
        shell_command,
        "validate-e2e",
        sql,
    ]
    return run_command(command)


def parse_json_lines(output: str, layer: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(output.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValidationError(
                f"JSON inválido na saída de {layer}, linha {line_number}."
            ) from error
        if not isinstance(row, dict):
            raise ValidationError(f"Registro inválido na saída de {layer}, linha {line_number}.")
        rows.append(row)
    return rows


def validate_source_snapshot(evidence: Evidence) -> None:
    customer_rows = query_mysql(
        "SELECT customer_id, tenant_id FROM customers ORDER BY customer_id"
    )
    customers: dict[int, str] = {}
    for row in customer_rows:
        parts = row.split("|", maxsplit=1)
        require(len(parts) == 2, f"Linha de cliente inválida: {row!r}.")
        customers[int(parts[0])] = parts[1]
    require(
        customers == CUSTOMERS,
        f"Snapshot MySQL divergente; esperado {CUSTOMERS}, encontrado {customers}.",
    )

    order_rows = query_postgres(
        "SELECT order_id, tenant_id, status, total_amount::text "
        "FROM orders ORDER BY order_id"
    )
    orders: dict[int, tuple[str, str, Decimal]] = {}
    for row in order_rows:
        parts = row.split("|")
        require(len(parts) == 4, f"Linha de pedido inválida: {row!r}.")
        try:
            orders[int(parts[0])] = (parts[1], parts[2], Decimal(parts[3]))
        except InvalidOperation as error:
            raise ValidationError(f"Valor total inválido no pedido {parts[0]}.") from error
    require(orders == ORDERS, f"Snapshot PostgreSQL divergente; encontrado {orders}.")

    target_rows = query_postgres(
        "SELECT status, to_char(updated_at AT TIME ZONE 'UTC', "
        "'YYYY-MM-DD HH24:MI:SS.US') FROM orders WHERE order_id = 5002"
    )
    require(len(target_rows) == 1, "Pedido seed 5002 necessário para a mutação não foi encontrado.")
    target_status, separator, updated_at = target_rows[0].partition("|")
    require(
        separator and target_status == "pending" and TIMESTAMP_PATTERN.fullmatch(updated_at),
        "Pedido seed 5002 não está no estado inicial pendente esperado.",
    )
    evidence.original_order_updated_at = updated_at


def read_kafka_events(topic: str) -> list[dict[str, Any]]:
    command = compose_command() + [
        "exec",
        "-T",
        "kafka",
        "/opt/kafka/bin/kafka-console-consumer.sh",
        "--bootstrap-server",
        "kafka:9092",
        "--topic",
        topic,
        "--from-beginning",
        "--timeout-ms",
        "2000",
    ]
    output = run_command(command, timeout=45)
    return parse_kafka_events(output, topic)


def parse_kafka_events(output: str, topic: str) -> list[dict[str, Any]]:
    event_lines = [
        line
        for line in output.splitlines()
        if line.strip() != "null"
        and not re.fullmatch(r"Processed a total of \d+ messages", line.strip())
    ]
    return parse_json_lines("\n".join(event_lines), f"Kafka/{topic}")


def archive_scan_code() -> str:
    return """
import json
from archiver import Settings, create_s3_client
from inspect_archive import object_keys, read_object_records

topics = {
    "cdc.foundation_source.customers": ("customers", "customer_id"),
    "cdc.public.orders": ("orders", "order_id"),
}
snapshot_ids = {"customers": set(), "orders": set()}
contains_email = False
settings = Settings.from_environment()
s3 = create_s3_client(settings)
for key, _size in object_keys(s3, settings.bucket):
    if not key.endswith(".jsonl.gz"):
        continue
    path, records = read_object_records(s3, settings.bucket, key)
    for record, _offset, _operation in records:
        contains_email = contains_email or b'"email"' in json.dumps(
            record, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        topic_info = topics.get(path.topic)
        value = record.get("value")
        if topic_info is None or not isinstance(value, dict) or value.get("op") != "r":
            continue
        collection, id_field = topic_info
        after = value.get("after")
        if isinstance(after, dict) and after.get(id_field) is not None:
            snapshot_ids[collection].add(int(after[id_field]))
print(json.dumps({
    "snapshot_ids": {key: sorted(value) for key, value in snapshot_ids.items()},
    "contains_email": contains_email,
}, sort_keys=True))
"""


def read_archive_evidence() -> tuple[dict[str, set[int]], bool]:
    command = compose_command("capture") + [
        "run",
        "--rm",
        "--no-deps",
        "--quiet",
        "--entrypoint",
        "python",
        "archiver",
        "-c",
        archive_scan_code(),
    ]
    output = run_command(command, timeout=120)
    rows = parse_json_lines(output, "MinIO")
    require(len(rows) == 1, "MinIO não retornou o resumo esperado do arquivo.")
    summary = rows[0]
    ids = summary.get("snapshot_ids")
    require(isinstance(ids, dict), "Resumo MinIO sem IDs do snapshot.")
    try:
        snapshot_ids = {
            "customers": {int(value) for value in ids["customers"]},
            "orders": {int(value) for value in ids["orders"]},
        }
    except (KeyError, TypeError, ValueError) as error:
        raise ValidationError("Resumo MinIO contém IDs inválidos.") from error
    return snapshot_ids, summary.get("contains_email") is True


def read_clickhouse_seed_events() -> list[dict[str, Any]]:
    sql = """
SELECT raw_event
FROM raw.cdc_events
WHERE
    (kafka_topic = 'cdc.foundation_source.customers'
        AND (JSONExtractUInt(raw_event, 'after', 'customer_id') IN (1001, 1002, 2001, 2002)
            OR JSONExtractUInt(raw_event, 'before', 'customer_id') IN (1001, 1002, 2001, 2002)))
    OR
    (kafka_topic = 'cdc.public.orders'
        AND (JSONExtractUInt(raw_event, 'after', 'order_id') IN (5001, 5002, 5003, 5004, 5005, 5006)
            OR JSONExtractUInt(raw_event, 'before', 'order_id') IN (5001, 5002, 5003, 5004, 5005, 5006)))
FORMAT JSONEachRow
"""
    return parse_json_lines(clickhouse_query(sql), "ClickHouse raw")


def event_snapshot_ids(topic: str, events: list[dict[str, Any]]) -> set[int]:
    id_field = "customer_id" if topic == CUSTOMER_TOPIC else "order_id"
    identifiers: set[int] = set()
    for event in events:
        if event.get("op") != "r":
            continue
        after = event.get("after")
        if not isinstance(after, dict) or after.get(id_field) is None:
            continue
        try:
            identifiers.add(int(after[id_field]))
        except (TypeError, ValueError) as error:
            raise ValidationError(f"ID de snapshot inválido no tópico {topic}.") from error
    return identifiers


def validate_transport(evidence: Evidence) -> None:
    errors: list[str] = []
    for topic in (CUSTOMER_TOPIC, ORDER_TOPIC):
        try:
            evidence.kafka_events[topic] = read_kafka_events(topic)
        except (OSError, subprocess.SubprocessError, ValidationError, ValueError) as error:
            errors.append(f"Kafka {topic}: {error}")

    try:
        evidence.archive_snapshot_ids, evidence.archive_contains_email = read_archive_evidence()
        evidence.archive_checked = True
    except (OSError, subprocess.SubprocessError, ValidationError, ValueError) as error:
        errors.append(f"MinIO: {error}")

    try:
        evidence.clickhouse_events = {
            CUSTOMER_TOPIC: [],
            ORDER_TOPIC: [],
        }
        for row in read_clickhouse_seed_events():
            raw_event = row.get("raw_event")
            if not isinstance(raw_event, str):
                raise ValidationError("raw.cdc_events retornou um raw_event inválido.")
            try:
                event = json.loads(raw_event)
            except json.JSONDecodeError as error:
                raise ValidationError("raw.cdc_events contém JSON inválido.") from error
            topic = event.get("source", {}).get("name")
            table = event.get("source", {}).get("table")
            if topic == "cdc" and table == "customers":
                evidence.clickhouse_events[CUSTOMER_TOPIC].append(event)
            elif topic == "cdc" and table == "orders":
                evidence.clickhouse_events[ORDER_TOPIC].append(event)
        evidence.clickhouse_checked = True
    except (OSError, subprocess.SubprocessError, ValidationError, ValueError, AttributeError) as error:
        errors.append(f"ClickHouse raw: {error}")

    for layer, get_ids in (
        (
            "Kafka",
            lambda topic: event_snapshot_ids(topic, evidence.kafka_events.get(topic, [])),
        ),
        ("MinIO", lambda topic: evidence.archive_snapshot_ids.get(
            "customers" if topic == CUSTOMER_TOPIC else "orders", set()
        )),
        (
            "ClickHouse raw",
            lambda topic: event_snapshot_ids(topic, evidence.clickhouse_events.get(topic, [])),
        ),
    ):
        for topic, expected in ((CUSTOMER_TOPIC, set(CUSTOMERS)), (ORDER_TOPIC, set(ORDERS))):
            missing = sorted(expected - get_ids(topic))
            if missing:
                errors.append(f"{layer}/{topic}: ausentes snapshots {missing}")
    if errors:
        raise ValidationError("; ".join(errors))


def contains_key(value: Any, key: str) -> bool:
    if isinstance(value, dict):
        return key in value or any(contains_key(item, key) for item in value.values())
    if isinstance(value, list):
        return any(contains_key(item, key) for item in value)
    return False


def validate_privacy(evidence: Evidence) -> None:
    require(
        CUSTOMER_TOPIC in evidence.kafka_events
        and ORDER_TOPIC in evidence.kafka_events
        and evidence.archive_checked
        and evidence.clickhouse_checked,
        "Coleta incompleta: não é possível concluir a verificação de email.",
    )
    kafka_email_topics = [
        topic
        for topic, events in evidence.kafka_events.items()
        if any(contains_key(event, "email") for event in events)
    ]
    require(
        not kafka_email_topics,
        f"Campo email encontrado nos tópicos Kafka: {kafka_email_topics}.",
    )
    require(not evidence.archive_contains_email, "Campo email encontrado em objetos do MinIO.")

    email_event_count = int(
        clickhouse_query(
            "SELECT count() FROM raw.cdc_events "
            "WHERE position(raw_event, '\"email\"') > 0 FORMAT TabSeparated",
            format_name="TabSeparated",
        ).strip()
    )
    evidence.clickhouse_contains_email = email_event_count > 0
    require(
        not evidence.clickhouse_contains_email,
        f"Campo email encontrado em {email_event_count} eventos brutos do ClickHouse.",
    )

    missing_models = set()
    model_rows = clickhouse_query(
        "SELECT concat(database, '.', name) FROM system.tables "
        "WHERE (database = 'analytics' AND name IN "
        "('stg_customers', 'stg_orders', 'business_orders')) "
        "OR (database = 'published' AND name = 'daily_paid_orders') "
        "FORMAT TabSeparated",
        format_name="TabSeparated",
    )
    expected_models = {
        "analytics.stg_customers",
        "analytics.stg_orders",
        "analytics.business_orders",
        "published.daily_paid_orders",
    }
    missing_models = expected_models - set(model_rows.splitlines())
    require(not missing_models, f"Modelos dbt ausentes: {sorted(missing_models)}.")

    email_columns = clickhouse_query(
        "SELECT concat(database, '.', table, '.', name) FROM system.columns "
        "WHERE database IN ('analytics', 'published') AND name = 'email' "
        "FORMAT TabSeparated",
        format_name="TabSeparated",
    )
    require(
        not email_columns.strip(),
        f"Colunas email encontradas em modelos dbt: {email_columns.strip()}.",
    )


def parse_metrics(output: str) -> dict[tuple[str, str], tuple[int, Decimal]]:
    metrics: dict[tuple[str, str], tuple[int, Decimal]] = {}
    for row in parse_json_lines(output, "published.daily_paid_orders"):
        try:
            key = (str(row["tenant_id"]), str(row["order_day"]))
            value = (int(row["paid_order_count"]), Decimal(str(row["paid_order_amount"])))
        except (KeyError, TypeError, ValueError, InvalidOperation) as error:
            raise ValidationError(f"Métrica publicada inválida: {row!r}.") from error
        require(key not in metrics, f"Grão duplicado na publicação: {key}.")
        metrics[key] = value
    return metrics


def read_published_metrics(
    *,
    username_variable: str = "CLICKHOUSE_USER",
    password_variable: str = "CLICKHOUSE_PASSWORD",
) -> dict[tuple[str, str], tuple[int, Decimal]]:
    sql = """
SELECT
    tenant_id,
    toString(order_day) AS order_day,
    paid_order_count,
    toString(paid_order_amount) AS paid_order_amount
FROM published.daily_paid_orders
ORDER BY tenant_id, order_day
FORMAT JSONEachRow
"""
    return parse_metrics(
        clickhouse_query(
            sql,
            username_variable=username_variable,
            password_variable=password_variable,
        )
    )


def run_dbt_build(
    *,
    source_database: str | None = None,
    replay_target: str | None = None,
) -> None:
    environment = None
    if source_database is not None or replay_target is not None:
        environment = os.environ.copy()
        if source_database is not None:
            environment["DBT_SOURCE_DATABASE"] = source_database
        if replay_target is not None:
            environment["DBT_REPLAY_TARGET"] = replay_target
    output = run_command(
        ["make", "-C", str(PROJECT_ROOT), "dbt-build"],
        env=environment,
        timeout=600,
    )
    summary = re.search(
        r"Done\. PASS=(\d+) WARN=(\d+) ERROR=(\d+) SKIP=(\d+) TOTAL=(\d+)",
        output,
    )
    require(summary is not None, "dbt build não retornou o resumo dos modelos e testes.")
    passed = int(summary.group(1))
    errors = int(summary.group(3))
    skipped = int(summary.group(4))
    require(
        passed > 0 and errors == 0 and skipped == 0,
        f"dbt build incompleto: PASS={passed}, ERROR={errors}, SKIP={skipped}.",
    )
    print(f"  dbt build: PASS={passed}, ERROR=0, SKIP=0.")


def validate_published_metrics() -> None:
    actual = read_published_metrics()
    require(
        actual == BASELINE_METRICS,
        f"Métricas seed divergentes; esperado {BASELINE_METRICS}, encontrado {actual}.",
    )


def validate_tenant_isolation() -> None:
    tenants = (
        (
            "tenant-alpha",
            "TENANT_ALPHA_CLICKHOUSE_USER",
            "TENANT_ALPHA_CLICKHOUSE_PASSWORD",
        ),
        (
            "tenant-beta",
            "TENANT_BETA_CLICKHOUSE_USER",
            "TENANT_BETA_CLICKHOUSE_PASSWORD",
        ),
    )
    for expected_tenant, username_variable, password_variable in tenants:
        sql = (
            "SELECT DISTINCT tenant_id FROM published.daily_paid_orders "
            "ORDER BY tenant_id FORMAT TabSeparated"
        )
        visible_tenants = clickhouse_query(
            sql,
            format_name="TabSeparated",
            username_variable=username_variable,
            password_variable=password_variable,
        ).splitlines()
        require(
            visible_tenants == [expected_tenant],
            f"{expected_tenant}: usuário viu tenants {visible_tenants}.",
        )

        try:
            clickhouse_query(
                "SELECT count() FROM raw.cdc_events FORMAT TabSeparated",
                format_name="TabSeparated",
                username_variable=username_variable,
                password_variable=password_variable,
            )
        except ValidationError as error:
            denied = any(
                marker in str(error).lower()
                for marker in ("access_denied", "not enough privileges", "code: 497")
            )
            require(denied, f"{expected_tenant}: acesso bruto falhou por motivo inesperado.")
        else:
            raise ValidationError(f"{expected_tenant}: usuário conseguiu consultar raw.cdc_events.")


def read_order_offset(order_id: int) -> int:
    output = clickhouse_query(
        "SELECT ifNull(max(kafka_offset), 0) FROM raw.cdc_events "
        f"WHERE kafka_topic = '{ORDER_TOPIC}' "
        f"AND (JSONExtractUInt(raw_event, 'after', 'order_id') = {order_id} "
        f"OR JSONExtractUInt(raw_event, 'before', 'order_id') = {order_id}) "
        "FORMAT TabSeparated",
        format_name="TabSeparated",
    ).strip()
    try:
        return int(output)
    except ValueError as error:
        raise ValidationError(f"Offset bruto inválido para o pedido {order_id}: {output!r}.") from error


def update_seed_order(status: str, updated_at_expression: str) -> None:
    require(status in {"paid", "pending"}, "Status de restauração inválido.")
    require(
        updated_at_expression == "clock_timestamp()"
        or re.fullmatch(
            r"TIMESTAMPTZ '\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{6}\+00'",
            updated_at_expression,
        )
        is not None,
        "Timestamp de atualização inválido.",
    )
    rows = execute_postgres(
        "UPDATE orders "
        f"SET status = '{status}', updated_at = {updated_at_expression} "
        "WHERE order_id = 5002 AND tenant_id = 'tenant-alpha' "
        "RETURNING order_id;"
    )
    require(rows == [str(SEED_ORDER_ID)], f"Não foi possível atualizar o pedido seed {SEED_ORDER_ID}.")


def wait_for_order_event(order_id: int, status: str, after_offset: int) -> int:
    deadline = time.monotonic() + WAIT_TIMEOUT_SECONDS
    last_error = "nenhum evento correspondente foi recebido"
    while time.monotonic() < deadline:
        try:
            output = clickhouse_query(
                "SELECT ifNull(max(kafka_offset), 0) FROM raw.cdc_events "
                f"WHERE kafka_topic = '{ORDER_TOPIC}' AND kafka_offset > {after_offset} "
                f"AND JSONExtractUInt(raw_event, 'after', 'order_id') = {order_id} "
                f"AND JSONExtractString(raw_event, 'after', 'status') = '{status}' "
                "AND JSONExtractString(raw_event, 'op') = 'u' FORMAT TabSeparated",
                format_name="TabSeparated",
            ).strip()
            offset = int(output)
            if offset > after_offset:
                return offset
            last_error = "evento ainda não chegou ao ClickHouse"
        except (ValidationError, ValueError) as error:
            last_error = str(error)
        time.sleep(WAIT_INTERVAL_SECONDS)
    raise ValidationError(
        f"Timeout aguardando pedido {order_id} com status {status} após offset "
        f"{after_offset}: {last_error}."
    )


def validate_update_and_restore(original_updated_at: str) -> None:
    require(
        TIMESTAMP_PATTERN.fullmatch(original_updated_at) is not None,
        "Timestamp original do pedido seed não é válido para restauração.",
    )
    errors: list[str] = []
    mutation_attempted = False
    try:
        before_metrics = read_published_metrics()
        require(
            before_metrics == BASELINE_METRICS,
            "A publicação não está nos valores seed antes da mutação.",
        )
        baseline_offset = read_order_offset(SEED_ORDER_ID)
        mutation_attempted = True
        update_seed_order("paid", "clock_timestamp()")
        paid_offset = wait_for_order_event(SEED_ORDER_ID, "paid", baseline_offset)
        run_dbt_build()
        changed_metrics = read_published_metrics()
        require(
            changed_metrics == UPDATED_METRICS,
            "A métrica não refletiu a mudança de pending para paid: "
            f"{changed_metrics}.",
        )
    except (ValidationError, OSError, subprocess.SubprocessError, ValueError) as error:
        errors.append(f"teste de atualização: {error}")
    finally:
        if mutation_attempted:
            restore_offset: int | None = None
            try:
                restore_timestamp = f"TIMESTAMPTZ '{original_updated_at}+00'"
                update_seed_order("pending", restore_timestamp)
            except (ValidationError, OSError, subprocess.SubprocessError, ValueError) as error:
                errors.append(f"restauração da origem: {error}")
            else:
                try:
                    restore_offset = wait_for_order_event(
                        SEED_ORDER_ID,
                        "pending",
                        paid_offset if "paid_offset" in locals() else baseline_offset,
                    )
                except (ValidationError, OSError, subprocess.SubprocessError, ValueError) as error:
                    errors.append(f"CDC da restauração: {error}")

            try:
                run_dbt_build()
                restored_metrics = read_published_metrics()
                require(
                    restored_metrics == BASELINE_METRICS,
                    f"A publicação não voltou aos valores seed: {restored_metrics}.",
                )
            except (ValidationError, OSError, subprocess.SubprocessError, ValueError) as error:
                errors.append(f"restauração da publicação: {error}")
            if restore_offset is not None:
                print("  Alteração do pedido revertida; publicação voltou aos valores seed.")

    if errors:
        raise ValidationError("; ".join(errors))


def run_step(name: str, action: Callable[[], None]) -> bool:
    try:
        action()
    except (
        ValidationError,
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
    ) as error:
        print(f"FAIL {name}: {error}", file=sys.stderr, flush=True)
        return False
    print(f"PASS {name}", flush=True)
    return True


def main() -> int:
    evidence = Evidence()
    require(ENV_FILE.is_file(), f"Arquivo de ambiente não encontrado: {ENV_FILE}.")

    results: dict[str, bool] = {}
    results["snapshot"] = run_step(
        "1/7 snapshot inicial de clientes e pedidos",
        lambda: validate_source_snapshot(evidence),
    )
    results["transport"] = run_step(
        "2/7 eventos de snapshot no Kafka, MinIO e ClickHouse bruto",
        lambda: validate_transport(evidence),
    )
    results["dbt"] = run_step("3/7 dbt build e testes", run_dbt_build)
    results["privacy"] = run_step(
        "4/7 ausência de email nos destinos analíticos",
        lambda: validate_privacy(evidence),
    )
    results["metrics"] = run_step(
        "5/7 indicadores publicados por tenant",
        validate_published_metrics,
    )
    results["isolation"] = run_step(
        "6/7 isolamento de consultas por tenant",
        validate_tenant_isolation,
    )

    prerequisites = ("snapshot", "transport", "dbt", "privacy", "metrics", "isolation")
    if all(results[name] for name in prerequisites):
        results["update"] = run_step(
            "7/7 atualização do indicador e restauração dos seeds",
            lambda: validate_update_and_restore(evidence.original_order_updated_at),
        )
    else:
        missing = [name for name in prerequisites if not results[name]]
        results["update"] = run_step(
            "7/7 atualização do indicador e restauração dos seeds",
            lambda: require(
                False,
                f"Etapa não executada; pré-requisitos com falha: {', '.join(missing)}.",
            ),
        )

    failures = [name for name, passed in results.items() if not passed]
    if failures:
        print(f"FAIL validação E2E: {len(failures)} etapa(s) com falha.", file=sys.stderr)
        return 1
    print("PASS validação E2E completa.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValidationError as error:
        print(f"FAIL inicialização: {error}", file=sys.stderr)
        raise SystemExit(1) from error
