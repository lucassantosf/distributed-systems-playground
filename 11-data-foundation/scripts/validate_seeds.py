#!/usr/bin/env python3
"""Validate the deterministic source fixtures across MySQL and PostgreSQL."""

from __future__ import annotations

import os
import subprocess
import sys


PROJECT_NAME = os.environ.get("PROJECT_NAME", "data-foundation")
ENV_FILE = os.environ.get("ENV_FILE", ".env")


def query_mysql(sql: str) -> list[str]:
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-p",
            PROJECT_NAME,
            "--env-file",
            ENV_FILE,
            "exec",
            "-T",
            "mysql",
            "sh",
            "-ec",
            'MYSQL_PWD="$MYSQL_PASSWORD" exec mysql --batch --skip-column-names '
            '--user="$MYSQL_USER" --database="$MYSQL_DATABASE"',
        ],
        input=sql,
        check=True,
        capture_output=True,
        text=True,
    )
    return [
        line.replace("\t", "|")
        for line in result.stdout.splitlines()
        if line
    ]


def query_postgres(sql: str) -> list[str]:
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-p",
            PROJECT_NAME,
            "--env-file",
            ENV_FILE,
            "exec",
            "-T",
            "postgres",
            "sh",
            "-ec",
            'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -X -v ON_ERROR_STOP=1 '
            '--username="$POSTGRES_USER" --dbname="$POSTGRES_DB" '
            '--tuples-only --no-align --field-separator="|"',
        ],
        input=sql,
        check=True,
        capture_output=True,
        text=True,
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def main() -> int:
    try:
        customers = query_mysql(
            "SELECT customer_id, tenant_id FROM customers ORDER BY customer_id"
        )
        orders = query_postgres(
            "SELECT customer_id, tenant_id FROM orders ORDER BY order_id"
        )
        customer_counts = query_mysql(
            "SELECT tenant_id, COUNT(*) FROM customers GROUP BY tenant_id ORDER BY tenant_id"
        )
        order_counts = query_postgres(
            "SELECT tenant_id, COUNT(*) FROM orders GROUP BY tenant_id ORDER BY tenant_id"
        )
        order_statuses = query_postgres(
            "SELECT status, COUNT(*) FROM orders GROUP BY status ORDER BY status"
        )

        customer_tenants = {
            customer_id: tenant_id
            for customer_id, tenant_id in (row.split("|", maxsplit=1) for row in customers)
        }
        order_customer_tenants = [
            tuple(row.split("|", maxsplit=1)) for row in orders
        ]

        require(len(customers) == 4, f"Esperados 4 clientes; encontrados {len(customers)}.")
        require(len(order_customer_tenants) == 6, f"Esperados 6 pedidos; encontrados {len(order_customer_tenants)}.")
        require(customer_counts == ["tenant-alpha|2", "tenant-beta|2"], "Distribuição de clientes por tenant inesperada.")
        require(order_counts == ["tenant-alpha|3", "tenant-beta|3"], "Distribuição de pedidos por tenant inesperada.")
        require(order_statuses == ["paid|4", "pending|2"], "Distribuição de status de pedidos inesperada.")

        missing_customers = sorted(
            {customer_id for customer_id, _ in order_customer_tenants}
            - set(customer_tenants)
        )
        require(
            not missing_customers,
            f"Pedidos referenciam customer_id inexistente: {missing_customers}.",
        )
        mismatched_tenants = sorted(
            (customer_id, tenant_id, customer_tenants[customer_id])
            for customer_id, tenant_id in order_customer_tenants
            if customer_tenants[customer_id] != tenant_id
        )
        require(
            not mismatched_tenants,
            f"Tenant do pedido difere do tenant do cliente: {mismatched_tenants}.",
        )

        print("PASS: 4 clientes distribuídos em 2 tenants.")
        print("PASS: 6 pedidos nos estados paid e pending.")
        print("PASS: todos os pedidos referenciam clientes do mesmo tenant.")
        return 0
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
