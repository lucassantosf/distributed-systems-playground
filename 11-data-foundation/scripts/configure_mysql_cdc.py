#!/usr/bin/env python3
"""Create or update the least-privilege MySQL account used by Debezium."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys

from compose_env import compose_environment


MYSQL_USER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def sql_literal(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def sql_identifier(value: str) -> str:
    return "`" + value.replace("`", "``") + "`"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=".env", help="Arquivo de ambiente do Docker Compose.")
    parser.add_argument("--project-name", default="data-foundation", help="Projeto Docker Compose.")
    args = parser.parse_args()

    try:
        environment = compose_environment(args.env_file, args.project_name, ("mysql",))
        username = environment["MYSQL_CDC_USER"]
        password = environment["MYSQL_CDC_PASSWORD"]
        database = environment["MYSQL_DATABASE"]
        if not MYSQL_USER.fullmatch(username):
            raise ValueError("MYSQL_CDC_USER deve conter somente letras, números e sublinhados.")
        if not password:
            raise ValueError("MYSQL_CDC_PASSWORD não pode ser vazio.")
        if not database:
            raise ValueError("MYSQL_DATABASE não pode ser vazio.")

        account = f"{sql_literal(username)}@'%'"
        database_identifier = sql_identifier(database)
        password_literal = sql_literal(password)
        statements = (
            f"CREATE USER IF NOT EXISTS {account} IDENTIFIED BY {password_literal};",
            f"ALTER USER {account} IDENTIFIED BY {password_literal};",
            f"GRANT SELECT, LOCK TABLES ON {database_identifier}.* TO {account};",
            f"GRANT RELOAD, SHOW DATABASES, REPLICATION SLAVE, REPLICATION CLIENT "
            f"ON *.* TO {account};",
        )
        command = [
            "docker",
            "compose",
            "-p",
            args.project_name,
            "--env-file",
            args.env_file,
            "exec",
            "-T",
            "mysql",
            "sh",
            "-ec",
            'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql --user=root --database="$MYSQL_DATABASE"',
        ]
        subprocess.run(
            command,
            input="\n".join(statements) + "\n",
            check=True,
            capture_output=True,
            text=True,
        )
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        detail = error.stderr.strip() if isinstance(error, subprocess.CalledProcessError) else str(error)
        print(f"Erro ao configurar o usuário CDC do MySQL: {detail}", file=sys.stderr)
        return 1

    print("Usuário CDC do MySQL configurado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
