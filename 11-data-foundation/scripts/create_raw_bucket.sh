#!/bin/sh
set -eu

PROJECT_NAME=${PROJECT_NAME:-data-foundation}
ENV_FILE=${ENV_FILE:-.env}

if [ ! -f "$ENV_FILE" ]; then
    printf 'Arquivo %s não encontrado. Execute: cp .env.example .env\n' "$ENV_FILE" >&2
    exit 1
fi

docker compose -p "$PROJECT_NAME" --env-file "$ENV_FILE" run --rm minio-client
