SHELL := /bin/sh
.DEFAULT_GOAL := help

PROJECT_NAME ?= data-foundation
COMPOSE ?= docker compose -p $(PROJECT_NAME)
ENV_FILE := .env

.PHONY: help check-env config up down status reset seed validate-seeds connect-status configure-postgres-cdc create-postgres-topic register-postgres-cdc configure-mysql-cdc create-mysql-topics register-mysql-cdc

help:
	@printf '%s\n' \
		'Comandos disponíveis:' \
		'  make config                 Validar a configuração do Compose' \
		'  make up                     Subir a infraestrutura local em background' \
		'  make status                 Mostrar estado e healthchecks' \
		'  make seed                   Criar tabelas e aplicar/reaplicar dados de exemplo' \
		'  make validate-seeds         Validar os dados e referências entre as fontes' \
		'  make connect-status         Verificar a API REST do Debezium Connect' \
		'  make configure-postgres-cdc Criar usuário e publication para o CDC de pedidos' \
		'  make create-postgres-topic Criar o tópico CDC de pedidos' \
		'  make register-postgres-cdc  Registrar/atualizar o conector Debezium de pedidos' \
		'  make configure-mysql-cdc    Criar usuário CDC com privilégios limitados' \
		'  make create-mysql-topics    Criar os tópicos CDC e de histórico de schema' \
		'  make register-mysql-cdc     Registrar/atualizar o conector Debezium de clientes' \
		'  make down                   Parar e remover containers (preserva volumes)' \
		'  make reset CONFIRM_RESET=yes  Remover containers e todos os volumes de dados'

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

down: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" down

status: check-env
	@$(COMPOSE) --env-file "$(ENV_FILE)" ps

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

reset: check-env
	@if [ "$(CONFIRM_RESET)" != "yes" ]; then \
		printf 'Isso apagará os dados locais dos bancos e do Kafka. Confirme com: make reset CONFIRM_RESET=yes\n' >&2; \
		exit 1; \
	fi
	@$(COMPOSE) --env-file "$(ENV_FILE)" down --volumes --remove-orphans
