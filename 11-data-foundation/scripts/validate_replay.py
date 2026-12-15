#!/usr/bin/env python3
"""Rebuild dbt output from MinIO and verify replay retries and duplicate stability."""

from __future__ import annotations

import sys
from uuid import uuid4

from validate_e2e import (
    BASELINE_METRICS,
    PROJECT_ROOT,
    ValidationError,
    clickhouse_query,
    compose_command,
    parse_json_lines,
    read_published_metrics,
    require,
    run_command,
    run_dbt_build,
)


OBJECT_BATCH_SIZE = 25


def archive_objects() -> list[str]:
    run_command(
        compose_command("capture")
        + ["exec", "-T", "archiver", "python", "/app/inspect_archive.py", "validate"],
        timeout=180,
    )
    output = run_command(
        compose_command("capture")
        + ["exec", "-T", "archiver", "python", "/app/inspect_archive.py", "list"],
        timeout=120,
    )
    objects = [
        row["object"]
        for row in parse_json_lines(output, "índice MinIO")
        if isinstance(row.get("object"), str) and row["object"].endswith(".jsonl.gz")
    ]
    require(objects, "Nenhum objeto CDC disponível no bucket MinIO.")
    topics = {"/".join(key.split("/")[1:2]) for key in objects}
    require(
        "cdc.public.orders" in topics and "cdc.foundation_source.customers" in topics,
        f"Arquivo incompleto; tópicos encontrados: {sorted(topics)}.",
    )
    return sorted(objects)


def replay_objects(objects: list[str], target: str) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for start in range(0, len(objects), OBJECT_BATCH_SIZE):
        command = compose_command("capture") + [
            "exec",
            "-T",
            "archiver",
            "python",
            "/app/replay_archive.py",
            "--target",
            target,
        ]
        for object_key in objects[start : start + OBJECT_BATCH_SIZE]:
            command.extend(["--object", object_key])

        output = run_command(command, timeout=180)
        rows = parse_json_lines(output, "replay MinIO")
        results.extend(row for row in rows if row.get("summary") is not True)
    return results


def replay_count(target: str, *, final: bool) -> int:
    modifier = " FINAL" if final else ""
    output = clickhouse_query(
        f"SELECT count() FROM replay.cdc_events{modifier} "
        f"WHERE replay_target = '{target}' FORMAT TabSeparated",
        format_name="TabSeparated",
    ).strip()
    try:
        return int(output)
    except ValueError as error:
        raise ValidationError(f"Contagem inválida para replay target {target}: {output!r}.") from error


def validate_replay_target(objects: list[str], target: str) -> None:
    run_command(
        ["make", "-C", str(PROJECT_ROOT), "init-clickhouse-replay"],
        timeout=60,
    )
    require(replay_count(target, final=True) == 0, f"Replay target {target} já contém dados.")

    first_pass = replay_objects(objects, target)
    require(
        len(first_pass) == len(objects)
        and all(row.get("status") == "processed" for row in first_pass),
        "A primeira execução não processou todos os objetos MinIO.",
    )
    first_count = replay_count(target, final=True)
    require(first_count > 0, "O replay não gravou eventos no ClickHouse.")

    second_pass = replay_objects(objects, target)
    require(
        len(second_pass) == len(objects)
        and all(row.get("status") == "already_processed" for row in second_pass),
        "A repetição do replay não reconheceu todos os objetos já processados.",
    )
    second_count = replay_count(target, final=True)
    require(
        second_count == first_count,
        f"Replay repetido alterou a contagem: antes={first_count}, depois={second_count}.",
    )


def validate_duplicate_stability(target: str, baseline: dict) -> None:
    before = read_published_metrics()
    require(before == baseline, "A reconstrução por replay não corresponde à publicação anterior.")

    clickhouse_query(
        "INSERT INTO replay.cdc_events "
        "(replay_target, kafka_topic, kafka_partition, kafka_offset, kafka_key, raw_event, is_tombstone) "
        "SELECT replay_target, kafka_topic, kafka_partition, kafka_offset, kafka_key, raw_event, is_tombstone "
        f"FROM replay.cdc_events WHERE replay_target = '{target}'",
        format_name="TabSeparated",
    )
    run_dbt_build(source_database="replay", replay_target=target)
    after = read_published_metrics()
    require(
        after == baseline,
        f"Duplicatas no replay alteraram a publicação: antes={baseline}, depois={after}.",
    )


def run_step(name: str, action) -> bool:
    try:
        action()
    except (ValidationError, OSError, ValueError, RuntimeError) as error:
        print(f"FAIL {name}: {error}", file=sys.stderr, flush=True)
        return False
    print(f"PASS {name}", flush=True)
    return True


def main() -> int:
    target = f"card73-{uuid4().hex[:12]}"
    baseline: dict | None = None
    results: list[bool] = []
    try:
        def capture_baseline() -> None:
            nonlocal baseline
            run_dbt_build(source_database="raw")
            baseline = read_published_metrics()
            require(
                baseline == BASELINE_METRICS,
                f"Publicação raw não está nos valores seed esperados: {baseline}.",
            )

        results.append(run_step("1/4 publicação raw inicial", capture_baseline))

        objects: list[str] = []

        def replay_minio() -> None:
            nonlocal objects
            objects = archive_objects()
            validate_replay_target(objects, target)

        replay_ok = run_step("2/4 reconstrução MinIO e retry idempotente", replay_minio)
        results.append(replay_ok)

        def compare_duplicate_output() -> None:
            require(baseline is not None, "Publicação raw inicial indisponível.")
            run_dbt_build(source_database="replay", replay_target=target)
            validate_duplicate_stability(target, baseline)

        results.append(
            run_step("3/4 equivalência dbt e estabilidade com duplicatas", compare_duplicate_output)
        )
    finally:
        def restore_raw_publication() -> None:
            run_dbt_build(source_database="raw")
            if baseline is not None:
                restored = read_published_metrics()
                require(
                    restored == baseline,
                    f"A publicação raw não foi restaurada: {restored}.",
                )

        results.append(run_step("4/4 restauração da publicação raw", restore_raw_publication))

    if not all(results):
        print(f"FAIL validação de replay: target={target}.", file=sys.stderr)
        return 1
    print(f"PASS validação de replay: target={target}.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValidationError as error:
        print(f"FAIL inicialização: {error}", file=sys.stderr)
        raise SystemExit(1) from error
