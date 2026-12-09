"""Resolve service environment variables from the Docker Compose configuration."""

from __future__ import annotations

import json
import subprocess


def compose_environment(
    env_file: str,
    project_name: str,
    service_names: tuple[str, ...],
) -> dict[str, str]:
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-p",
            project_name,
            "--env-file",
            env_file,
            "config",
            "--format",
            "json",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    compose_config = json.loads(result.stdout)
    services = compose_config.get("services", {})
    if not isinstance(services, dict):
        raise ValueError("O Docker Compose não retornou uma lista válida de serviços.")

    resolved: dict[str, str] = {}
    for service_name in service_names:
        service = services.get(service_name)
        if not isinstance(service, dict):
            raise ValueError(f"O serviço {service_name} não foi encontrado no Docker Compose.")
        environment = service.get("environment", {})
        if not isinstance(environment, dict):
            raise ValueError(
                f"O serviço {service_name} não possui variáveis de ambiente válidas no Compose."
            )
        for key, value in environment.items():
            if not isinstance(key, str) or not isinstance(value, str):
                continue
            if key in resolved and resolved[key] != value:
                raise ValueError(f"A variável {key} tem valores conflitantes entre serviços.")
            resolved[key] = value
    return resolved
