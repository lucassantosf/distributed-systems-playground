from __future__ import annotations

import argparse
import base64
import sys
import urllib.error
import urllib.parse
import urllib.request

from compose_env import compose_environment


def sql_identifier(value: str) -> str:
    return value.replace("`", "``")


def sql_string(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def execute_clickhouse(base_url: str, auth: str, statement: str) -> None:
    url = f"{base_url}/?{urllib.parse.urlencode({'query': statement})}"
    request = urllib.request.Request(
        url,
        data=b"",
        method="POST",
        headers={"Authorization": f"Basic {auth}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(str(exc.reason)) from exc


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", default=".env")
    parser.add_argument("--project-name", default="data-foundation")
    args = parser.parse_args()

    env = compose_environment(
        env_file=args.env_file,
        project_name=args.project_name,
        service_names=("clickhouse",),
    )
    admin_user = env["CLICKHOUSE_USER"]
    admin_password = env["CLICKHOUSE_PASSWORD"]

    tenants = (
        (
            "tenant-alpha",
            env["TENANT_ALPHA_CLICKHOUSE_USER"],
            env["TENANT_ALPHA_CLICKHOUSE_PASSWORD"],
        ),
        (
            "tenant-beta",
            env["TENANT_BETA_CLICKHOUSE_USER"],
            env["TENANT_BETA_CLICKHOUSE_PASSWORD"],
        ),
    )

    auth = base64.b64encode(f"{admin_user}:{admin_password}".encode()).decode()
    base_url = "http://127.0.0.1:8123"

    try:
        for tenant_id, user_name, password in tenants:
            user = sql_identifier(user_name)
            role = sql_identifier(f"{user_name}_role")
            policy = sql_identifier(f"{user_name}_published_policy")
            tenant = sql_string(tenant_id)
            password_sql = sql_string(password)

            statements = (
                f"CREATE ROLE IF NOT EXISTS `{role}`",
                f"CREATE USER IF NOT EXISTS `{user}` IDENTIFIED WITH plaintext_password BY '{password_sql}'",
                f"ALTER USER `{user}` SETTINGS readonly = 2",
                f"REVOKE ALL ON raw.* FROM `{user}`",
                f"REVOKE ALL ON published.* FROM `{user}`",
                f"GRANT SELECT ON published.daily_paid_orders TO `{user}`",
                f"GRANT `{role}` TO `{user}`",
                f"DROP ROW POLICY IF EXISTS `{policy}` ON published.daily_paid_orders",
                (
                    f"CREATE ROW POLICY `{policy}` ON published.daily_paid_orders "
                    f"FOR SELECT USING tenant_id = '{tenant}' "
                    f"TO `{role}`"
                ),
            )
            for statement in statements:
                execute_clickhouse(base_url, auth, statement)
    except RuntimeError as exc:
        print(f"Falha ao configurar isolamento entre tenants: {exc}", file=sys.stderr)
        return 1

    for tenant_id, user_name, _ in tenants:
        print(f"{tenant_id}: usuário {user_name} com política de linha SELECT.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
