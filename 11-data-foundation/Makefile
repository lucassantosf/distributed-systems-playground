SHELL := /bin/sh
.DEFAULT_GOAL := help

PROJECT_NAME ?= data-foundation
COMPOSE ?= docker compose -p $(PROJECT_NAME)
ENV_FILE := .env

.PHONY: help check-env config up down status check-stack reset seed validate-seeds connect-status verify-connectors configure-postgres-cdc create-postgres-topic register-postgres-cdc configure-mysql-cdc create-mysql-topics register-mysql-cdc create-raw-bucket init-clickhouse-raw init-clickhouse-kafka init-clickhouse-replay init-clickhouse-dbt init-clickhouse-published configure-metabase-user configure-tenant-isolation build-dbt dbt-debug dbt-compile dbt-sources dbt-run-staging dbt-run-publication dbt-test dbt-build validate-e2e test-e2e validate-replay build-archiver start-archiver stop-archiver test-archiver test-connectors archive-list archive-read archive-report archive-validate replay-archive

help:
	@printf '%s\n' \
		'Comandos disponíveis:' \
		'  make config                 Validar a configuração do Compose' \
		'  make up                     Subir a infraestrutura local em background' \
		'  make status                 Mostrar estado e healthchecks' \
		'  make check-stack            Exigir que os serviços principais estejam saudáveis' \
		'  make seed                   Criar tabelas e aplicar/reaplicar dados de exemplo' \
		'  make validate-seeds         Validar os dados e referências entre as fontes' \
		'  make connect-status         Verificar a API REST do Debezium Connect' \
		'  make verify-connectors      Exigir que os conectores e suas tasks estejam RUNNING' \
		'  make configure-postgres-cdc Criar usuário e publication para o CDC de pedidos' \
		'  make create-postgres-topic Criar o tópico CDC de pedidos' \
		'  make register-postgres-cdc  Registrar/atualizar o conector Debezium de pedidos' \
		'  make configure-mysql-cdc    Criar usuário CDC com privilégios limitados' \
		'  make create-mysql-topics    Criar os tópicos CDC e de histórico de schema' \
		'  make register-mysql-cdc     Registrar/atualizar o conector Debezium de clientes' \
		'  make create-raw-bucket      Garantir que o bucket raw exista no MinIO' \
		'  make init-clickhouse-raw    Criar idempotentemente a tabela bruta no ClickHouse' \
		'  make init-clickhouse-kafka  Iniciar ingestão contínua de Kafka para ClickHouse' \
		'  make init-clickhouse-replay Criar a área e o registro de replay no ClickHouse' \
		'  make init-clickhouse-dbt    Criar o database de destino do dbt no ClickHouse' \
		'  make init-clickhouse-published Criar o database published no ClickHouse' \
		'  make configure-metabase-user Criar o usuário de leitura do Metabase no published' \
		'  make configure-tenant-isolation Criar usuários e políticas de linha por tenant' \
		'  make build-dbt              Construir a imagem local do dbt e dbt-clickhouse' \
		'  make dbt-debug              Validar conexão e perfil dbt/ClickHouse' \
		'  make dbt-compile            Compilar os modelos dbt' \
		'  make dbt-sources            Listar as fontes declaradas no projeto dbt' \
		'  make dbt-run-staging        Executar os modelos da camada staging' \
		'  make dbt-run-publication    Executar os modelos de negócio e publicação' \
		'  make dbt-test               Executar os testes dbt de qualidade e contrato' \
		'  make dbt-build              Executar dbt build (modelos e testes)' \
		'  make validate-e2e           Executar a validação ponta a ponta' \
		'  make test-e2e               Executar os testes unitários do validador E2E' \
		'  make validate-replay        Reconstruir e comparar os dados via MinIO' \
		'  make test-connectors        Executar os testes do verificador de conectores' \
		'  make replay-archive OBJECT=... [REPLAY_TARGET=sandbox] Reproduzir objeto MinIO' \
		'  make build-archiver         Construir a imagem do arquivador e ferramentas' \
		'  make start-archiver         Iniciar o consumidor Kafka que arquiva no MinIO' \
		'  make stop-archiver          Parar o consumidor de arquivamento' \
		'  make test-archiver          Executar os testes automatizados do arquivador' \
		'  make archive-list           Listar objetos arquivados no MinIO' \
		'  make archive-read OBJECT=... Descomprimir e exibir um objeto' \
		'  make archive-report         Contar eventos por origem, offsets e operação' \
		'  make archive-validate       Validar gzip, JSON Lines e metadados' \
		'  make down                   Parar e remover containers (preserva volumes)' \
		'  make reset CONFIRM_RESET=yes  Remover containers e todos os volumes de dados (inclui ClickHouse)'

check-env:
	@if [ ! -f "$(ENV_FILE)" ]; then \
		printf 'Arquivo .env não encontrado. Execute: cp .env.example .env\n' >&2; \
		exit 1; \
	fi

config: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" config --quiet
	@printf 'Configuração do Docker Compose válida.\n'

up: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" up -d
	@PROJECT_NAME="$(PROJECT_NAME)" ENV_FILE="$(ENV_FILE)" sh scripts/create_raw_bucket.sh

down: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" down

status: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" ps

check-stack: check-env
	@set -eu; \
	services='postgres mysql kafka connect minio clickhouse metabase'; \
	output=$$($(COMPOSE) --env-file "$(ENV_FILE)" ps --format '{{.Service}} {{.State}} {{.Health}}'); \
	for service in $$services; do \
		state=$$(printf '%s\n' "$$output" | awk -v service="$$service" '$$1 == service { print $$2 " " $$3; exit }'); \
		if [ "$$state" != "running healthy" ]; then \
			printf 'FAIL: serviço %s esperado como "running healthy", encontrado "%s".\n' "$$service" "$${state:-ausente}" >&2; \
			printf '%s\n' "$$output" >&2; \
			exit 1; \
		fi; \
		printf 'PASS: %s saudável.\n' "$$service"; \
	done

seed: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T mysql sh -ec 'MYSQL_PWD="$$MYSQL_PASSWORD" exec mysql --user="$$MYSQL_USER" --database="$$MYSQL_DATABASE"' < sources/mysql/schema.sql
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T postgres sh -ec 'PGPASSWORD="$$POSTGRES_PASSWORD" exec psql -X -v ON_ERROR_STOP=1 --username="$$POSTGRES_USER" --dbname="$$POSTGRES_DB"' < sources/postgres/schema.sql
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T mysql sh -ec 'MYSQL_PWD="$$MYSQL_PASSWORD" exec mysql --user="$$MYSQL_USER" --database="$$MYSQL_DATABASE"' < sources/mysql/seed.sql
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T postgres sh -ec 'PGPASSWORD="$$POSTGRES_PASSWORD" exec psql -X -v ON_ERROR_STOP=1 --username="$$POSTGRES_USER" --dbname="$$POSTGRES_DB"' < sources/postgres/seed.sql
	@printf 'Schemas e seeds aplicados nas fontes.\n'

validate-seeds: check-env
	@PROJECT_NAME="$(PROJECT_NAME)" ENV_FILE="$(ENV_FILE)" python3 scripts/validate_seeds.py

connect-status: check-env
	@python3 scripts/connectors.py status

verify-connectors: check-env connect-status
	@python3 scripts/connectors.py verify postgresql-orders mysql-customers

configure-postgres-cdc: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T postgres sh -ec 'PGPASSWORD="$$POSTGRES_PASSWORD" exec psql -X -v ON_ERROR_STOP=1 --username="$$POSTGRES_USER" --dbname="$$POSTGRES_DB"' < sources/postgres/cdc-user.sql

create-postgres-topic: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists --topic cdc.public.orders --partitions 1 --replication-factor 1

register-postgres-cdc: check-env configure-postgres-cdc create-postgres-topic
	@python3 scripts/connectors.py --env-file "$(ENV_FILE)" --project-name "$(PROJECT_NAME)" register postgresql-orders capture/connectors/postgres-orders.json

configure-mysql-cdc: check-env
	@python3 scripts/configure_mysql_cdc.py --env-file "$(ENV_FILE)" --project-name "$(PROJECT_NAME)"

create-mysql-topics: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists --topic cdc.foundation_source.customers --partitions 1 --replication-factor 1
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists --topic schema-history-foundation-mysql --partitions 1 --replication-factor 1

register-mysql-cdc: check-env configure-mysql-cdc create-mysql-topics
	@python3 scripts/connectors.py --env-file "$(ENV_FILE)" --project-name "$(PROJECT_NAME)" register mysql-customers capture/connectors/mysql-customers.json

create-raw-bucket: check-env
	@PROJECT_NAME="$(PROJECT_NAME)" ENV_FILE="$(ENV_FILE)" sh scripts/create_raw_bucket.sh

init-clickhouse-raw: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T clickhouse sh -ec \
		'clickhouse-client --user "$$CLICKHOUSE_USER" --password "$$CLICKHOUSE_PASSWORD" --multiquery' \
		< warehouse/clickhouse/001_raw_events.sql

init-clickhouse-kafka: check-env create-postgres-topic create-mysql-topics init-clickhouse-raw
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T clickhouse sh -ec \
		'clickhouse-client --user "$$CLICKHOUSE_USER" --password "$$CLICKHOUSE_PASSWORD" --multiquery' \
		< warehouse/clickhouse/002_kafka_ingest.sql

init-clickhouse-replay: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T clickhouse sh -ec \
		'clickhouse-client --user "$$CLICKHOUSE_USER" --password "$$CLICKHOUSE_PASSWORD" --multiquery' \
		< warehouse/clickhouse/003_replay.sql

init-clickhouse-dbt: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T clickhouse sh -ec \
		'clickhouse-client --user "$$CLICKHOUSE_USER" --password "$$CLICKHOUSE_PASSWORD" --multiquery' \
		< warehouse/clickhouse/004_analytics.sql

init-clickhouse-published: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" exec -T clickhouse sh -ec \
		'clickhouse-client --user "$$CLICKHOUSE_USER" --password "$$CLICKHOUSE_PASSWORD" --multiquery' \
		< warehouse/clickhouse/005_published.sql

configure-metabase-user: check-env init-clickhouse-published
	@python3 scripts/configure_metabase.py --env-file "$(ENV_FILE)" --project-name "$(PROJECT_NAME)"

configure-tenant-isolation: check-env init-clickhouse-published
	@python3 scripts/configure_tenant_isolation.py --env-file "$(ENV_FILE)" --project-name "$(PROJECT_NAME)"

build-dbt: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile tools build dbt

dbt-debug: check-env build-dbt init-clickhouse-dbt
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile tools run --rm dbt debug

dbt-compile: check-env build-dbt init-clickhouse-dbt
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile tools run --rm dbt compile

dbt-sources: check-env build-dbt init-clickhouse-dbt
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile tools run --rm dbt ls --resource-type source

dbt-run-staging: check-env build-dbt init-clickhouse-dbt
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile tools run --rm dbt run --select path:models/staging

dbt-run-publication: check-env build-dbt init-clickhouse-dbt init-clickhouse-published
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile tools run --rm dbt run --select path:models/business path:models/published

dbt-test: check-env build-dbt init-clickhouse-dbt init-clickhouse-published
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile tools run --rm dbt test

dbt-build: check-env build-dbt init-clickhouse-dbt init-clickhouse-published
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile tools run --rm dbt build

validate-e2e: check-env
	@if [ ! -f scripts/validate_e2e.py ]; then \
		printf 'Validador E2E não encontrado: scripts/validate_e2e.py\n' >&2; \
		exit 1; \
	fi
	@PROJECT_NAME="$(PROJECT_NAME)" ENV_FILE="$(ENV_FILE)" python3 scripts/validate_e2e.py

test-e2e:
	@PYTHONPATH=scripts python3 -m unittest discover -s scripts/tests -p 'test_validate_e2e.py'

validate-replay: check-env
	@PROJECT_NAME="$(PROJECT_NAME)" ENV_FILE="$(ENV_FILE)" python3 scripts/validate_replay.py

test-connectors:
	@PYTHONPATH=scripts python3 -m unittest discover -s scripts/tests -p 'test_connectors.py'

build-archiver: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile capture build archiver

start-archiver: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile capture up -d --build archiver

stop-archiver: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile capture stop archiver

test-archiver: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile capture build archiver
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile capture run --rm --no-deps --entrypoint python archiver -m unittest discover -s /app/tests

archive-list: check-env build-archiver
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile capture run --rm --no-deps --entrypoint python archiver /app/inspect_archive.py list

archive-read: check-env build-archiver
	@if [ -z "$(OBJECT)" ]; then \
		printf 'Informe a chave do objeto: make archive-read OBJECT=<chave>\n' >&2; \
		exit 1; \
	fi
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile capture run --rm --no-deps --entrypoint python archiver /app/inspect_archive.py read "$(OBJECT)"

archive-report: check-env build-archiver
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile capture run --rm --no-deps --entrypoint python archiver /app/inspect_archive.py report

archive-validate: check-env build-archiver
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile capture run --rm --no-deps --entrypoint python archiver /app/inspect_archive.py validate

replay-archive: check-env build-archiver init-clickhouse-replay
	@if [ -z "$(OBJECT)" ]; then \
		printf 'Informe a chave do objeto: make replay-archive OBJECT=<chave> [REPLAY_TARGET=sandbox]\n' >&2; \
		exit 1; \
	fi
	@$(COMPOSE) --env-file "$(ENV_FILE)" --profile capture run --rm --no-deps --entrypoint python archiver \
		/app/replay_archive.py --target "$(if $(REPLAY_TARGET),$(REPLAY_TARGET),sandbox)" --object "$(OBJECT)"

reset: check-env
	@if [ "$(CONFIRM_RESET)" != "yes" ]; then \
		printf 'Isso apagará os dados locais dos bancos, Kafka, MinIO e ClickHouse. Confirme com: make reset CONFIRM_RESET=yes\n' >&2; \
		exit 1; \
	fi
	@$(COMPOSE) --env-file "$(ENV_FILE)" down --volumes --remove-orphans
