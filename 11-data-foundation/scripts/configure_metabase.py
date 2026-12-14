from __future__ import annotations

import base64
import sys
import argparse
import urllib.error
import urllib.parse
import urllib.request

from compose_env import compose_environment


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
    metabase_user = env["METABASE_CLICKHOUSE_USER"]
    metabase_password = env["METABASE_CLICKHOUSE_PASSWORD"]

    statements = [
        "CREATE DATABASE IF NOT EXISTS published",
        (
            f"CREATE USER IF NOT EXISTS `{metabase_user}` "
            f"IDENTIFIED WITH plaintext_password BY '{metabase_password}'"
        ),
        f"ALTER USER `{metabase_user}` SETTINGS readonly = 2",
        f"GRANT SELECT ON published.* TO `{metabase_user}`",
        f"REVOKE ALL ON raw.* FROM `{metabase_user}`",
    ]
    base_url = "http://127.0.0.1:8123"
    auth = base64.b64encode(f"{admin_user}:{admin_password}".encode()).decode()

    for statement in statements:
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
            print(
                f"Falha ao configurar o usuário do Metabase no ClickHouse "
                f"(HTTP {exc.code}: {exc.read().decode(errors='replace')})",
                file=sys.stderr,
            )
            return 1
        except urllib.error.URLError as exc:
            print(f"Falha ao configurar o usuário do Metabase no ClickHouse: {exc}", file=sys.stderr)
            return 1

    print(f"Usuário {metabase_user} configurado com acesso somente leitura a published.*.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
