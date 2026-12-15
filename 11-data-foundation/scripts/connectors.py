#!/usr/bin/env python3
"""Inspect Debezium Connect and idempotently register connector configs."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from compose_env import compose_environment


DEFAULT_URL = "http://localhost:8083"
ENVIRONMENT_VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
SENSITIVE_CONFIG_KEY = re.compile(r"(password|secret|token|credential)", re.IGNORECASE)


def request_json(url: str, method: str = "GET", payload: object | None = None) -> object:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=10) as response:
            body = response.read()
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Connect respondeu HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise RuntimeError(f"Não foi possível acessar {url}: {error.reason}") from error

    if not body:
        return {}
    return json.loads(body)


def resolve_config(config: dict[str, str], environment: dict[str, str]) -> dict[str, str]:
    def replace_variable(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in environment:
            raise ValueError(f"A variável {name} não foi encontrada no ambiente do Compose.")
        return environment[name]

    return {
        key: ENVIRONMENT_VARIABLE.sub(replace_variable, value)
        for key, value in config.items()
    }


def redact_secrets(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if SENSITIVE_CONFIG_KEY.search(key) else redact_secrets(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    return value


def verify_connector(base_url: str, name: str) -> dict[str, object]:
    result = request_json(f"{base_url}/connectors/{name}/status")
    if not isinstance(result, dict):
        raise RuntimeError(f"Connect retornou um estado inválido para o conector {name}.")

    connector = result.get("connector")
    tasks = result.get("tasks")
    if not isinstance(connector, dict) or not isinstance(tasks, list):
        raise RuntimeError(f"Connect retornou um estado incompleto para o conector {name}.")

    connector_state = connector.get("state")
    task_states = [task.get("state") for task in tasks if isinstance(task, dict)]
    if (
        len(task_states) != len(tasks)
        or not task_states
        or connector_state != "RUNNING"
        or any(state != "RUNNING" for state in task_states)
    ):
        raise RuntimeError(
            f"Conector {name} não está saudável: "
            f"connector={connector_state!r}, tasks={task_states!r}."
        )

    return {"name": name, "connector": connector_state, "tasks": task_states}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL, help="URL base da API REST do Connect.")
    parser.add_argument("--env-file", default=".env", help="Arquivo de ambiente usado pelo Docker Compose.")
    parser.add_argument("--project-name", default="data-foundation", help="Nome do projeto Docker Compose.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="Consultar a raiz da API e confirmar disponibilidade.")
    commands.add_parser("list", help="Listar os conectores registrados.")
    commands.add_parser("plugins", help="Listar os plugins de conectores instalados.")

    verify_parser = commands.add_parser(
        "verify",
        help="Exigir que conectores registrados e suas tasks estejam RUNNING.",
    )
    verify_parser.add_argument("names", nargs="+", help="Nomes dos conectores a verificar.")

    show_parser = commands.add_parser("show", help="Consultar configuração e estado de um conector.")
    show_parser.add_argument("name")

    register_parser = commands.add_parser(
        "register",
        help="Criar ou atualizar um conector usando PUT (operação idempotente).",
    )
    register_parser.add_argument("name")
    register_parser.add_argument("config", type=Path, help="Arquivo JSON contendo a configuração do conector.")

    args = parser.parse_args()
    base_url = args.url.rstrip("/")

    try:
        if args.command == "status":
            result = request_json(base_url)
        elif args.command == "list":
            result = request_json(f"{base_url}/connectors")
        elif args.command == "plugins":
            result = request_json(f"{base_url}/connector-plugins")
        elif args.command == "verify":
            result = [verify_connector(base_url, name) for name in args.names]
        elif args.command == "show":
            result = {
                "config": redact_secrets(
                    request_json(f"{base_url}/connectors/{args.name}/config")
                ),
                "status": request_json(f"{base_url}/connectors/{args.name}/status"),
            }
        else:
            with args.config.open(encoding="utf-8") as config_file:
                config = json.load(config_file)
            if not isinstance(config, dict) or not all(
                isinstance(key, str) and isinstance(value, str)
                for key, value in config.items()
            ):
                raise ValueError("A configuração deve ser um objeto JSON de propriedades string.")
            config = resolve_config(
                config,
                compose_environment(args.env_file, args.project_name, ("postgres", "mysql")),
            )
            request_json(
                f"{base_url}/connectors/{args.name}/config",
                method="PUT",
                payload=config,
            )
            print(json.dumps({"name": args.name, "status": "registered_or_updated"}))
            return 0
    except (OSError, json.JSONDecodeError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Erro: {error}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
