# 11 — Data Foundation
## Descrição
Este projeto explora, em um cenário genérico, como organizar dados de diferentes sistemas operacionais em uma fundação comum para análise e tomada de decisão.

À medida que uma organização cresce, cada sistema pode desenvolver seus próprios processos para extrair, tratar e disponibilizar dados. As regras de negócio acabam espalhadas, novas análises dependem de mudanças em vários lugares e os resultados podem divergir. Consultas analíticas também podem competir com as operações do dia a dia, enquanto dados sem histórico dificultam corrigir regras e reconstruir resultados passados.

A proposta conceitual é separar a captura dos dados, sua preservação, sua transformação em informações compreensíveis para o negócio e sua disponibilização para diferentes consumidores. A fundação deve permitir que as equipes evoluam as análises sem acoplar cada sistema operacional a cada painel ou relatório.

## Problema a explorar

O protótipo deverá representar uma organização que:

- mantém dados distribuídos por vários sistemas e fontes;
- precisa combinar esses dados para acompanhar processos e indicadores do negócio;
- possui regras de transformação e definições de métricas que podem mudar;
- precisa consultar o histórico para corrigir ou recalcular resultados;
- atende consumidores internos e, em alguns casos de uso, consumidores de diferentes clientes;
- precisa limitar a exposição de dados sensíveis e assegurar que cada cliente acesse somente seus próprios dados;
- demanda diferentes ritmos de atualização, de acordo com a necessidade de cada informação.

O desafio é criar um fluxo compreensível e confiável, no qual as fontes não precisem conhecer os consumidores analíticos, os dados possam ser reconstruídos a partir de um histórico preservado e as informações publicadas tenham significado e limites de acesso claros.

## Objetivos conceituais

- Centralizar a responsabilidade pelas transformações e definições analíticas.
- Preservar dados históricos para permitir auditoria, correção e reprocessamento.
- Evitar que análises pesadas prejudiquem os sistemas que sustentam as operações.
- Separar dados recebidos, dados organizados para análise e dados preparados para consumo.
- Tornar explícitos a qualidade, o significado, a origem e a responsabilidade pelos dados.
- Considerar privacidade, acesso mínimo necessário e isolamento entre clientes ao longo do fluxo.
- Permitir diferentes necessidades de atualização sem tratar todas as fontes da mesma forma.

## Camadas conceituais

```text
Sistemas e fontes de dados
          │
          ▼
1. Captura e proteção das origens
          │
          ▼
2. Preservação dos dados brutos e do histórico
          │
          ▼
3. Transformação e publicação
          │
          ▼
4. Consumo analítico

Preocupações transversais: governança, qualidade, acesso, privacidade,
acompanhamento do fluxo e responsabilidades.
```

### 1. Captura e proteção das origens

Recebe dados dos sistemas que executam as operações da organização. Sua responsabilidade é transportar os dados necessários sem incorporar regras analíticas e sem sobrecarregar as origens.

Esta camada também define quais informações podem seguir adiante e qual ritmo de atualização faz sentido para cada fonte ou conjunto de dados.

Neste protótipo, Debezium Connect executa conectores que obtêm um snapshot inicial e, depois, acompanham as mudanças confirmadas nos logs transacionais das fontes (WAL no PostgreSQL e binlog no MySQL). Isso evita depender de consultas periódicas que releem tabelas inteiras, embora o snapshot e a captura ainda consumam recursos das origens. Kafka recebe esses eventos e os mantém temporariamente em tópicos: funciona como um fluxo intermediário que desacopla as fontes dos consumidores, permitindo que cada consumidor leia no seu ritmo e retome a partir de offsets disponíveis.

### 2. Preservação dos dados brutos e do histórico

Mantém uma cópia rastreável dos dados recebidos, preservando sua origem e suas mudanças ao longo do tempo. Essa camada deve permitir que informações sejam revistas e que resultados históricos sejam reconstruídos sem depender de novas consultas aos sistemas operacionais.

O dado preservado representa o que foi recebido; interpretações e regras de negócio pertencem às camadas seguintes. Kafka é o transporte e buffer temporário do fluxo, não o arquivo histórico de longo prazo: neste protótipo, o MinIO cumpre o papel de arquivo durável, e o ClickHouse mantém uma cópia bruta consultável.

### 3. Transformação e publicação

Converte os dados preservados em conjuntos coerentes e úteis para análise. O trabalho pode incluir padronização, correção de inconsistências, combinação de fontes e aplicação de definições de negócio. Essas transformações organizam os dados em etapas progressivamente mais úteis para as equipes e para os consumidores previstos.

Os dados disponibilizados para consumo devem ser estáveis e compreensíveis. Sua publicação funciona como um contrato: mudanças devem ser avaliadas para não alterar silenciosamente o significado ou interromper análises que dependem deles. As transformações devem ter responsáveis e definições explícitas para que uma métrica importante não assuma significados diferentes em áreas ou relatórios distintos.

Quando o cenário envolve múltiplos clientes, os dados publicados precisam manter contexto suficiente para que o acesso possa ser limitado corretamente a cada cliente.

### 4. Consumo analítico

É a camada em que pessoas e aplicações consultam informações para acompanhar resultados, explorar tendências e apoiar decisões. Os consumidores devem usar dados publicados e definições compartilhadas, em vez de recriar regras essenciais de negócio por conta própria.

O consumo pode atender públicos diferentes, como equipes internas e clientes, com permissões e experiências adequadas a cada público.

## Preocupações transversais

Essas responsabilidades atravessam as camadas e não pertencem a um único ponto do fluxo:

| Preocupação | Questão a responder |
|---|---|
| Governança e responsabilidade | Quem conhece cada dado, define seu significado e responde por mudanças? |
| Qualidade | Como identificar dados incompletos, inconsistentes, atrasados ou duplicados? |
| Acompanhamento do fluxo | Como saber se os dados chegaram, foram processados e estão atualizados? |
| Acesso e privacidade | Quais dados cada pessoa ou consumidor pode acessar, e por quanto tempo devem ser mantidos? |
| Isolamento entre clientes | Como garantir que informações de um cliente não sejam expostas a outro? |
| Reprocessamento | Como recalcular resultados quando uma regra muda ou um problema é corrigido? |
| Mudanças nas fontes | Como perceber e tratar alterações que afetam os dados recebidos? |

## Stack do protótipo

Todos os componentes rodam localmente com Docker Compose. Não há cobrança de serviços em nuvem nem dependência de contas ou APIs pagas; a máquina ainda consome recursos, energia e espaço em disco. As imagens e dependências devem ter versões fixadas, evitando o uso de `latest`.

| Papel | Tecnologia |
|---|---|
| Sistemas de origem | PostgreSQL e MySQL |
| Captura de mudanças (CDC) | Debezium Connect e conectores Debezium |
| Transporte e buffer de eventos | Apache Kafka em modo KRaft |
| Arquivamento do bruto | MinIO, compatível com a API S3 |
| Consumidor de arquivamento | Python 3.12, `confluent-kafka` e `boto3` |
| Camada analítica e área consultável do bruto | ClickHouse |
| Transformações e testes | dbt Core com `dbt-clickhouse` |
| Painéis | Metabase Open Source |
| Execução local | Docker Compose e comandos `make` |

O Debezium Connect captura as mudanças das fontes e as publica nos tópicos Kafka. Kafka desacopla a captura dos consumidores e retém eventos temporariamente, conforme a política de retenção do broker/tópico; isso facilita o consumo e a recuperação operacional, mas não substitui o arquivo histórico. A partir do Kafka, os eventos serão arquivados no MinIO e consumidos também pelo ClickHouse para consulta e transformação. O MinIO preserva os eventos recebidos; o ClickHouse mantém uma cópia consultável para os modelos dbt. O dbt publica os conjuntos de dados consumidos pelo Metabase.

![Diagrama das quatro camadas conceituais e dos componentes da stack local, do PostgreSQL e MySQL até os painéis no Metabase.](docs/architecture/data-foundation-flow.svg)

*O diagrama mostra também que MinIO e ClickHouse consomem o fluxo de forma independente, e que o isolamento por tenant deve ser aplicado no ClickHouse, não apenas como filtro visual no painel.*

### Cenário de dados sintéticos

- **MySQL:** tabela `customers` com `customer_id`, `tenant_id`, `display_name`, `email`, `created_at` e `updated_at`. `email` existe apenas para validar que a captura o exclui.
- **PostgreSQL:** tabela `orders` com `order_id`, `tenant_id`, `customer_id`, `status`, `total_amount`, `created_at` e `updated_at`.
- Os dados seed devem conter pelo menos dois tenants, clientes e pedidos em diferentes estados. Devem permitir demonstrar inserção, atualização e exclusão.
- Os identificadores e valores são fictícios. Nenhum dado pessoal real deve ser usado.
- A métrica principal publicada será o valor de pedidos com status `paid`, agrupado por tenant e dia de criação. O filtro e a definição da métrica não podem variar entre consumidores.
- A coluna `tenant_id` é obrigatória nas tabelas publicadas. `email` não pode aparecer nos tópicos Kafka, arquivos do MinIO, tabelas brutas do ClickHouse, modelos dbt publicados ou painéis.

## Epics e Cards

Os cards são sequenciais: cada card deve deixar o projeto executável e validado antes do próximo começar. A stack fica local; não adicionar Airflow/Dagster ou um portal nesta versão. Para execução automatizada, usar comandos `make` ou scripts locais.

### Epic 1 — Base local e sistemas de origem

**Foco:** preparar a infraestrutura local e as fontes sintéticas. É um pré-requisito para a Camada 1, mas ainda não implementa o fluxo de captura entre camadas.

**[OK] Card 1.1 — Estrutura inicial e Docker Compose**

Preparar a estrutura do projeto para `compose/`, `sources/`, `capture/`, `warehouse/`, `transform/`, `scripts/` e `docs/`. Criar `docker-compose.yml`, `.env.example`, `.gitignore` e um `Makefile`. Não adicionar segredos ao repositório; as credenciais locais devem vir do `.env`.

Nesta etapa, o Compose deve subir somente PostgreSQL e MySQL, cada um com volume nomeado, healthcheck e portas documentadas. Adicionar comandos `make up`, `make down` e `make status`. O `down` normal não deve apagar volumes; limpeza de dados deve exigir um comando separado e explícito.

**Concluído quando:** `docker compose up -d` inicia os dois bancos, os healthchecks ficam saudáveis, os comandos do Makefile funcionam e as instruções para configurar `.env` estão documentadas.

#### Validar o Card 1.1

Pré-requisitos: Docker Engine com Docker Compose v2 e `make`. A partir desta pasta:

```bash
cp .env.example .env
make config
make up
make status
```

Espere até que `postgres` e `mysql` apareçam como `healthy`. As portas ficam acessíveis apenas na máquina local: PostgreSQL em `127.0.0.1:5432` e MySQL em `127.0.0.1:3306`. Os valores podem ser alterados no `.env` se essas portas já estiverem ocupadas.

Para parar os containers sem apagar os dados:

```bash
make down
```

Para apagar explicitamente os volumes e recriar os bancos do zero:

```bash
make reset CONFIRM_RESET=yes
```

O comando de reset é destrutivo para os dados locais. O Card 1.1 cobre a infraestrutura; as tabelas e os dados de exemplo pertencem ao Card 1.2.

**[OK] Card 1.2 — Esquema e dados sintéticos**

Criar scripts SQL versionados para as tabelas `customers` no MySQL e `orders` no PostgreSQL conforme o cenário de dados sintéticos. Incluir `tenant_id` nas duas tabelas e `email` em `customers`, pois a exclusão dessa coluna será validada depois.

Criar seeds determinísticos para pelo menos dois tenants, com clientes e pedidos em estados `pending` e `paid`. Incluir comandos para aplicar e reaplicar os seeds sem duplicar registros. Não inserir regras analíticas nas tabelas de origem.

**Concluído quando:** é possível consultar ambos os bancos, confirmar que os pedidos referenciam `customer_id` existentes em `customers` e obter os dados esperados após reaplicar os seeds.

#### Validar o Card 1.2

Com os serviços iniciados pelo Card 1.1, aplique as tabelas e os dados de exemplo:

```bash
make seed
make validate-seeds
```

O seed cria quatro clientes e seis pedidos sintéticos distribuídos entre `tenant-alpha` e `tenant-beta`. Os clientes usam endereços de e-mail reservados em `example.invalid`. Pedidos e clientes residem em bancos distintos, portanto o vínculo por `customer_id` é validado pelo script e não por uma foreign key entre bancos.

Para confirmar que reaplicar os seeds não duplica registros e restaura os valores determinísticos:

```bash
make seed
make validate-seeds
```

O resultado esperado são três verificações `PASS`: clientes distribuídos em dois tenants, pedidos em estados `paid` e `pending`, e todos os pedidos ligados a clientes do mesmo tenant.

### Epic 2 — Captura de mudanças

**Camada conceitual:** 1 — Captura e proteção das origens. **Foco:** transportar mudanças das fontes e filtrar dados que não devem seguir adiante.

Neste epic, Debezium Connect é o runtime que hospeda e gerencia os conectores: eles fazem o snapshot inicial e capturam alterações do WAL/binlog, publicando eventos nos tópicos Kafka. Kafka recebe e distribui esse fluxo para consumidores independentes, como o arquivador do Epic 3 e a ingestão bruta do Epic 4. Sua retenção é temporária e operacional; o histórico durável fica no MinIO, não no Kafka. O Card 2.1 prepara Kafka e Connect; os Cards 2.2 e 2.3 configuram a captura de cada fonte.

**[OK] Card 2.1 — Kafka e Debezium Connect**

Apache Kafka 3.9.0 roda em modo KRaft e Debezium Connect 3.0.0.Final executa como worker. Ambos compartilham a rede Docker `data-network` com PostgreSQL e MySQL. Kafka persiste seu estado em um volume nomeado; configurações, offsets e estados do Connect ficam nos tópicos internos do Kafka, com fator de replicação adequado ao broker local de nó único.

As únicas portas novas publicadas no host são Kafka `127.0.0.1:29092` e a API REST do Connect `127.0.0.1:8083`; ambas podem ser alteradas no `.env`. A comunicação entre containers usa `kafka:9092`. O utilitário `scripts/connectors.py` consulta a API e registra configurações usando `PUT`, que cria ou atualiza o conector sem duplicá-lo. Nenhum conector de origem é registrado neste card; isso fica para os cards 2.2 e 2.3. Não há agendador externo.

**Concluído quando:** Kafka e Connect ficam saudáveis, a API lista os plugins MySQL e PostgreSQL, os tópicos internos do worker ficam persistidos no Kafka e reiniciar os containers não exige recriar manualmente a infraestrutura.

#### Validar o Card 2.1

Suba os containers e aguarde até `kafka` e `connect` aparecerem como `healthy`:

```bash
make up
make status
make connect-status
python3 scripts/connectors.py list
python3 scripts/connectors.py plugins
```

O comando `plugins` deve listar `io.debezium.connector.mysql.MySqlConnector` e `io.debezium.connector.postgresql.PostgresConnector`. Para inspecionar o broker e seus tópicos internos:

```bash
docker compose -p data-foundation exec -T kafka \
  /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --list
```

Para registrar ou atualizar um conector quando houver uma configuração pronta, passe um arquivo JSON com as propriedades do conector (sem o campo `name`):

```bash
python3 scripts/connectors.py register <nome> <arquivo-config.json>
python3 scripts/connectors.py show <nome>
```

Repetir `register` com o mesmo nome e configuração atualiza o mesmo recurso. Para uma porta REST diferente de `8083`, informe `--url http://localhost:<porta>`. `make down` preserva os volumes, inclusive o estado KRaft e os tópicos internos do Connect; `make reset CONFIRM_RESET=yes` remove também esses dados.

**[OK] Card 2.2 — Conector CDC do PostgreSQL**

Configurar o PostgreSQL para replicação lógica e criar um usuário de replicação com os privilégios mínimos necessários. Registrar um conector Debezium para a tabela `orders`, com snapshot inicial e captura das mudanças posteriores. Usar um tópico com nome previsível, por exemplo `cdc.public.orders`.

O PostgreSQL usa `wal_level=logical`, quatro emissores WAL e quatro slots de replicação. A role dedicada tem `LOGIN`, `REPLICATION` e acesso de leitura somente à tabela publicada. O connector usa uma publication previamente criada e restrita à tabela `public.orders`, além de um slot lógico persistente. O tópico deve ser criado explicitamente antes do registro, pois a criação automática de tópicos do broker está desabilitada. Configurações do connector ficam em `capture/connectors/postgres-orders.json`; credenciais são resolvidas do ambiente do Compose e não ficam nos arquivos versionados. O consumidor recebe o envelope Debezium em JSON sem schema wrapper, preservando as operações de snapshot, criação, atualização e exclusão.

**Concluído quando:** o snapshot inicial publica os pedidos; inserir, atualizar e excluir um pedido na origem produz eventos correspondentes no tópico; o status do conector pode ser inspecionado por script.

#### Validar o Card 2.2

Na primeira execução, com `.env` configurado, aplique schema e seeds antes de habilitar o connector:

```bash
make up
make seed
make register-postgres-cdc
python3 scripts/connectors.py show postgresql-orders
```

O status do connector e da task deve ser `RUNNING`. Na primeira execução, o tópico `cdc.public.orders` recebe seis eventos `op: "r"` do snapshot inicial:

```bash
docker compose -p data-foundation exec -T kafka \
  /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server kafka:9092 \
  --topic cdc.public.orders \
  --from-beginning \
  --max-messages 6 \
  --property print.key=true \
  --property print.value=true
```

Para validar as mudanças incrementais, guarde o offset atual antes das alterações:

```bash
OFFSET=$(docker compose -p data-foundation exec -T kafka \
  /opt/kafka/bin/kafka-get-offsets.sh \
  --bootstrap-server kafka:9092 \
  --topic cdc.public.orders \
  --time -1 | cut -d: -f3)
```

Insira, atualize e exclua um pedido de teste:

```bash
docker compose -p data-foundation exec -T postgres sh -ec \
  'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -X -v ON_ERROR_STOP=1 --username="$POSTGRES_USER" --dbname="$POSTGRES_DB"' <<'SQL'
INSERT INTO orders (order_id, tenant_id, customer_id, status, total_amount, created_at, updated_at)
VALUES (5999, 'tenant-alpha', 1001, 'pending', 12.34, '2026-02-05 10:00:00+00', '2026-02-05 10:00:00+00');

UPDATE orders SET status = 'paid', updated_at = '2026-02-05 10:05:00+00' WHERE order_id = 5999;
DELETE FROM orders WHERE order_id = 5999;
SQL
```

Leia os quatro registros publicados desde o offset salvo — insert, update, delete e tombstone — e confira `op: "c"`, `op: "u"` e `op: "d"`:

```bash
docker compose -p data-foundation exec -T kafka \
  /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server kafka:9092 \
  --topic cdc.public.orders \
  --partition 0 \
  --offset "$OFFSET" \
  --max-messages 4 \
  --property print.key=true \
  --property print.value=true
```

O connector mantém o slot e seus offsets ao reiniciar; reexecutar `make register-postgres-cdc` reaplica a mesma configuração sem criar outro connector. O comando `make configure-postgres-cdc` também pode ser repetido com segurança. Não execute `make seed` após iniciar a captura, a menos que queira que os upserts dos dados de exemplo apareçam como eventos de atualização. O slot de replicação mantém WAL enquanto o connector está parado; não deixe o connector pausado por longos períodos em um ambiente com pouco espaço em disco.

**[OK] Card 2.3 — Conector CDC do MySQL e minimização**

O MySQL 8.4.4 grava o binlog em formato `ROW`, com imagem completa das linhas e retenção de sete dias. O script `scripts/configure_mysql_cdc.py` cria/atualiza o usuário CDC sem colocar a senha em arquivos SQL versionados; ele recebe somente leitura e lock na base de origem, além dos privilégios globais exigidos pelo snapshot e pela replicação. `make register-mysql-cdc` cria os tópicos necessários e registra o conector `mysql-customers`.

O conector captura somente `foundation_source.customers` e publica em `cdc.foundation_source.customers`. A allowlist `column.include.list` inclui `customer_id`, `tenant_id`, `display_name`, `created_at` e `updated_at`; `email` continua na origem, mas não é incluído nos eventos de dados. Não há transformação de negócio no connector. O tópico `schema-history-foundation-mysql`, com uma partição, é interno ao Debezium; a emissão de eventos de alteração de schema está desabilitada.

**Concluído quando:** snapshot, inserções, atualizações e exclusões de clientes chegam ao tópico; a busca por `email` nas mensagens consumidas não encontra valores; os conectores continuam saudáveis após reinício do Connect.

#### Validar o Card 2.3

Na primeira execução, aplique schema e seeds antes de registrar o conector:

```bash
make up
make seed
make register-mysql-cdc
python3 scripts/connectors.py show mysql-customers
```

O status do connector e da task deve ser `RUNNING`. O snapshot inicial publica quatro eventos `op: "r"` em `cdc.foundation_source.customers`:

```bash
docker compose -p data-foundation exec -T kafka \
  /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server kafka:9092 \
  --topic cdc.foundation_source.customers \
  --from-beginning \
  --max-messages 4 \
  --property print.key=false
```

Confira que cada campo `after` contém somente `customer_id`, `tenant_id`, `display_name`, `created_at` e `updated_at`; nenhum evento deve conter `email`.

Para testar insert, update e delete sem alterar os registros dos seeds, guarde o offset atual:

```bash
OFFSET=$(docker compose -p data-foundation exec -T kafka \
  /opt/kafka/bin/kafka-get-offsets.sh \
  --bootstrap-server kafka:9092 \
  --topic cdc.foundation_source.customers \
  --time -1 | cut -d: -f3)
```

Crie um cliente de teste, altere-o e remova-o:

```bash
docker compose -p data-foundation exec -T mysql sh -ec \
  'MYSQL_PWD="$MYSQL_PASSWORD" exec mysql --user="$MYSQL_USER" --database="$MYSQL_DATABASE"' <<'SQL'
INSERT INTO customers (customer_id, tenant_id, display_name, email, created_at, updated_at)
VALUES (9001, 'tenant-alpha', 'Cliente CDC Teste', 'cdc-test@example.invalid', '2026-03-01 09:00:00.000000', '2026-03-01 09:00:00.000000');
UPDATE customers SET display_name = 'Cliente CDC Atualizado', updated_at = '2026-03-01 09:05:00.000000' WHERE customer_id = 9001;
DELETE FROM customers WHERE customer_id = 9001;
SQL
```

Leia os três eventos de mudança e o tombstone de exclusão a partir do offset guardado:

```bash
docker compose -p data-foundation exec -T kafka \
  /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server kafka:9092 \
  --topic cdc.foundation_source.customers \
  --partition 0 \
  --offset "$OFFSET" \
  --max-messages 4 \
  --property print.key=false
```

Confirme as operações `op: "c"`, `op: "u"` e `op: "d"` e que nenhum dos quatro registros contém `email`. Para verificar a recuperação após reinício do Connect:

```bash
docker compose -p data-foundation restart connect
python3 scripts/connectors.py show mysql-customers
python3 scripts/connectors.py show postgresql-orders
```

Ambos os connectors e suas tasks devem voltar ao estado `RUNNING`. Evite reaplicar `make seed` depois de iniciar os connectors, a menos que queira publicar as atualizações dos registros de exemplo como eventos CDC.

### Epic 3 — Preservação do bruto

**Camada conceitual:** 2 — Preservação dos dados brutos e do histórico. **Foco:** arquivar os eventos recebidos de forma rastreável e permitir recuperação/reprocessamento.

Esta camada transforma o fluxo temporário do Kafka em um arquivo bruto que pode ser consultado e relido sem acessar novamente os bancos de origem. O **MinIO** fornece armazenamento local de objetos compatível com a API S3: é usado para guardar os lotes de eventos com seus envelopes originais e metadados, em vez de manter o histórico apenas sujeito à retenção do Kafka. O volume Docker mantém esses objetos quando os containers são recriados, mas, por estar na mesma máquina, não protege contra falha ou perda do disco.

O **arquivador em Python** é o consumidor entre Kafka e MinIO. `confluent-kafka` lê os tópicos CDC e seus offsets; `boto3` grava os objetos no MinIO. Ele agrupa eventos em lotes, preserva cada evento completo como JSON Lines comprimido (`.jsonl.gz`) e registra no caminho do objeto origem, tópico, partição e faixa de offsets. Não aplica regras de negócio nem transforma o conteúdo: essa responsabilidade fica na Camada 3. O arquivador só confirma os offsets Kafka depois de gravar o objeto com sucesso, para evitar avançar o consumo antes de preservar os dados.

**[OK] Card 3.1 — MinIO e convenção de arquivamento**

Adicionar MinIO ao Compose com volume persistente, credenciais locais vindas do `.env` e bucket `raw`. O MinIO representa o armazenamento de objetos no protótipo; o bucket separa e organiza os arquivos brutos. O serviço de inicialização usa MinIO Client e `scripts/create_raw_bucket.sh` para garantir idempotentemente que o bucket exista, tanto ao executar `make up` quanto com `make create-raw-bucket`.

Definir o caminho dos objetos para identificar origem, tópico, partição e faixa de offsets, por exemplo `raw/<origem>/<topico>/partition=<n>/offsets=<inicio>-<fim>.jsonl.gz`. Os objetos são imutáveis: um reprocessamento não pode sobrescrever silenciosamente um arquivo já arquivado.

**Concluído quando:** MinIO fica saudável, o bucket é criado automaticamente, pode ser acessado localmente pela API S3 em `http://localhost:9000` e pelo console em `http://localhost:9001`, e os dados permanecem após reiniciar o container. As portas podem ser alteradas no `.env`; a persistência local não protege contra perda do disco.

**Nota sobre as imagens:** as imagens públicas oficiais do MinIO Community não estão disponíveis para pull anônimo neste ambiente. Para manter o protótipo local sem custo, o Compose usa as imagens Bitnami legadas do servidor e do MinIO Client com tags fixas. Elas não recebem manutenção; são adequadas apenas para este protótipo e não devem ser promovidas a produção.

#### Validar o Card 3.1

Configure as credenciais locais (não reutilize em outros ambientes) e suba a stack. `make up` também cria o bucket:

```bash
cp .env.example .env
make config
make up
make status
make create-raw-bucket
```

O serviço `minio` deve aparecer como `healthy`. O bucket `raw` é criado por `make up`; repetir `make create-raw-bucket` confirma que a operação é idempotente. Acesse o console em `http://localhost:9001` usando `MINIO_ROOT_USER` e `MINIO_ROOT_PASSWORD` do `.env`, ou liste o bucket com o MinIO Client:

```bash
docker compose -p data-foundation --env-file .env run --rm \
  --entrypoint /bin/sh minio-client -ec \
  'mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null && mc ls local'
```

Para validar que o volume preserva objetos ao reiniciar o container:

```bash
docker compose -p data-foundation --env-file .env run --rm \
  --entrypoint /bin/sh minio-client -ec \
  'mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null && printf "persistente\n" | mc pipe local/raw/card-3.1-check.txt'
docker compose -p data-foundation --env-file .env restart minio
make status
docker compose -p data-foundation --env-file .env run --rm \
  --entrypoint /bin/sh minio-client -ec \
  'mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null && mc cat local/raw/card-3.1-check.txt && mc rm local/raw/card-3.1-check.txt'
```

`make down` preserva o volume `minio_data`; `make reset CONFIRM_RESET=yes` remove esse volume junto com os demais dados locais.

**[OK] Card 3.2 — Arquivador Kafka para MinIO**

O serviço `archiver` roda em Python 3.12 e usa `confluent-kafka` para consumir os tópicos `cdc.public.orders` e `cdc.foundation_source.customers`, e `boto3` para gravar no bucket `raw` via API S3 do MinIO. Ele usa um grupo Kafka próprio (`foundation-minio-archiver`) e começa em `earliest` para arquivar o backlog na primeira execução. O serviço fica no perfil Compose `capture` e é iniciado separadamente para não consumir dados antes da configuração dos conectores.

Cada lote é limitado por quantidade de mensagens, bytes serializados ou tempo. O objeto contém uma linha JSON por mensagem, com o envelope Debezium completo e metadados Kafka (tópico, partição, offset, timestamp, chave, headers e indicação de tombstone). O objeto é gzip (`.jsonl.gz`) e seu caminho no bucket é `raw/<origem>/<topico>/partition=<n>/offsets=<inicio>-<fim>.jsonl.gz`; como `raw` é o bucket, a chave dentro dele começa pela origem. O arquivador não aplica regras de negócio nem altera o conteúdo dos eventos.

O consumidor desabilita o commit automático e só confirma o offset após a gravação do objeto. A entrega é *at-least-once*: se o processo cair depois do upload e antes do commit, o lote pode ser tentado novamente. A chave determinística e a gravação condicional impedem substituir silenciosamente um objeto; uma tentativa repetida com conteúdo diferente falha explicitamente. Como o tamanho do lote pode mudar num replay, eventos podem aparecer em mais de um objeto; tópico, partição e offset permitem deduplicá-los posteriormente. Os logs registram tópico, partição, faixa de offsets, quantidade e resultado, nunca o payload.

**Concluído quando:** eventos de ambos os tópicos aparecem no bucket com os envelopes preservados; parar e reiniciar o arquivador não perde eventos; nenhum objeto contém a coluna `email`.

#### Validar o Card 3.2

Execute os testes unitários e inicie o consumidor depois que os conectores estiverem `RUNNING`:

```bash
make test-archiver
make start-archiver
docker compose -p data-foundation --env-file .env --profile capture logs --tail 50 archiver
```

Os logs devem mostrar lotes gravados de ambos os tópicos. Liste os objetos e confira os offsets confirmados pelo grupo dedicado:

```bash
docker compose -p data-foundation --env-file .env run --rm \
  --entrypoint /bin/sh minio-client -ec \
  'mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null && mc find local/raw'

docker compose -p data-foundation exec -T kafka \
  /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka:9092 \
  --describe \
  --group foundation-minio-archiver
```

Para verificar que os arquivos são JSON Lines válidos e que nenhum contém `email`:

```bash
set -o pipefail
docker compose -p data-foundation --env-file .env run --rm \
  --entrypoint /bin/sh minio-client -ec \
  'mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null && mc find local/raw --name "*.jsonl.gz" | while IFS= read -r object; do mc cat "$object" | gzip -dc; done' |
python3 -c 'import json,sys; events=[json.loads(line) for line in sys.stdin if line.strip()]; topics={event["kafka"]["topic"] for event in events}; assert topics >= {"cdc.public.orders","cdc.foundation_source.customers"}; assert all("email" not in json.dumps(event).lower() for event in events); print(f"PASS: {len(events)} eventos JSON válidos dos dois tópicos e sem email.")'
```

Para comprovar a retomada após uma parada, use `make stop-archiver`, gere uma alteração de teste nas duas fontes como nos Cards 2.2 e 2.3, e execute `make start-archiver`. O grupo deve alcançar os novos offsets e os objetos correspondentes devem aparecer no MinIO. O arquivador permanece ativo até ser parado; `make down` também o remove junto com os demais containers.

**[OK] Card 3.3 — Inspeção e validação do arquivo**

O script `capture/archiver/inspect_archive.py` lê somente o bucket MinIO; não consulta PostgreSQL/MySQL e não altera nem exclui objetos. Os comandos `make archive-list`, `make archive-read OBJECT=<chave>`, `make archive-report` e `make archive-validate` permitem listar objetos, exibir um arquivo descomprimido, contar eventos por origem/tópico/partição/faixa de offsets/operação e validar a integridade.

O relatório em JSON Lines inclui os limites de offsets e a contagem por operação para cada objeto. A validação verifica o caminho, a integridade gzip, cada linha JSON, os metadados Kafka e a correspondência entre tópico/partição/offsets do conteúdo e o nome do objeto. Um objeto inválido é reportado explicitamente e faz o comando terminar com código diferente de zero.

**Concluído quando:** é possível reconstruir a quantidade de eventos arquivados e detectar um arquivo inválido sem conexão com PostgreSQL ou MySQL.

#### Validar o Card 3.3

Com o MinIO iniciado e pelo menos um lote arquivado:

```bash
make archive-list
make archive-report
make archive-validate
```

`archive-list` mostra chave e tamanho de cada objeto. `archive-report` imprime uma linha JSON por objeto e operação, com origem, tópico, partição, faixa de offsets e quantidade; a última linha resume objetos e eventos.

Para ler um objeto, copie uma chave retornada por `make archive-list`:

```bash
make archive-read OBJECT=postgres/cdc.public.orders/partition=0/offsets=0-29.jsonl.gz
```

O comando descomprime o `.jsonl.gz` no terminal sem modificar o objeto. `make archive-validate` deve terminar com `PASS`; se um arquivo estiver corrompido, tiver JSON inválido ou metadados inconsistentes, mostrará o objeto e a causa e retornará erro.

### Epic 4 — Área bruta consultável no ClickHouse

**Camada conceitual:** 2 — Preservação dos dados brutos e do histórico. **Foco:** manter uma cópia bruta consultável para as transformações posteriores, sem substituir o arquivo histórico.

Esta camada recebe os eventos CDC e os disponibiliza para consultas sem aplicar regras de negócio. O **ClickHouse** é usado como banco analítico colunar: permite consultar grandes volumes de eventos com eficiência, mantendo a área `raw` separada dos bancos transacionais. A tabela persistente guarda o envelope CDC original e os metadados Kafka para rastrear cada evento; ela é append-only para preservar o que foi recebido. O ClickHouse não substitui o MinIO: o **MinIO** continua sendo o arquivo durável e imutável, enquanto a tabela `raw` oferece uma cópia prática para consultas e transformações posteriores.

Para a ingestão contínua, a **tabela Kafka do ClickHouse** consome os tópicos CDC usando um grupo próprio, independente do arquivador do Epic 3. Uma **materialized view** transfere as mensagens recebidas para a tabela persistente; assim, a tabela Kafka funciona como transporte, e não como destino de consulta ou lugar para regras de negócio. O replay do Card 4.3 usa **Python** para ler objetos selecionados do MinIO e reconstruir os eventos em uma tabela isolada no ClickHouse. Isso permite testar recuperação e reprocessamento sem consultar as origens, republicar no Kafka ou misturar o replay com o fluxo contínuo.

**[OK] Card 4.1 — ClickHouse e tabela de eventos brutos**

O serviço `clickhouse` usa a imagem `clickhouse/clickhouse-server:24.12.6.70-alpine`, um volume persistente e healthcheck. A porta HTTP fica disponível somente em `127.0.0.1:8123` por padrão, e usuário, senha e porta podem ser configurados no `.env` com base no `.env.example`. O script `warehouse/clickhouse/001_raw_events.sql` cria idempotentemente o database `raw` e a tabela append-only `raw.cdc_events`, tanto na inicialização de um volume novo quanto ao executar `make init-clickhouse-raw`.

A tabela armazena tópico, partição, offset, horário de ingestão e o envelope CDC original como texto em `raw_event`. A ordenação por tópico, partição e offset permite localizar duplicatas sem descartar os envelopes recebidos. Ela usa o mecanismo `MergeTree`, não aplica transformações e não define colunas para dados excluídos na captura; o envelope enviado deve respeitar a allowlist definida no Epic 2.

**Concluído quando:** o ClickHouse fica saudável, a tabela bruta pode ser consultada e um evento de teste pode ser inserido e recuperado sem alteração do JSON original.

#### Validar o Card 4.1

Suba a stack e confirme que o serviço `clickhouse` está `healthy`:

```bash
make config
make up
make status
```

Com o serviço `clickhouse` em estado `healthy`, aplique (ou reaplique) o DDL:

```bash
make init-clickhouse-raw
```

Confirme que a tabela existe:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "DESCRIBE TABLE raw.cdc_events"'
```

Insira um evento sintético de validação e consulte o envelope armazenado:

```bash
printf '%s\n' '{"kafka_topic":"card_4_1_validation","kafka_partition":0,"kafka_offset":1,"raw_event":"{\"op\":\"c\",\"after\":{\"test_id\":1}}"}' \
  | docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
    'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "INSERT INTO raw.cdc_events FORMAT JSONEachRow"'

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT raw_event FROM raw.cdc_events WHERE kafka_topic = '\''card_4_1_validation'\'' AND kafka_partition = 0 AND kafka_offset = 1 ORDER BY ingested_at DESC LIMIT 1 FORMAT TabSeparatedRaw"'
```

O resultado esperado é exatamente `{"op":"c","after":{"test_id":1}}`. Para exercitar a identificação de duplicatas, repita o `INSERT` do evento de validação; a consulta abaixo mostrará duas cópias do mesmo tópico, partição e offset, mantendo o envelope nas duas linhas:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT kafka_topic, kafka_partition, kafka_offset, count() AS copies FROM raw.cdc_events GROUP BY kafka_topic, kafka_partition, kafka_offset HAVING copies > 1"'
```

O evento de validação permanece na tabela. Para conferir que o volume o preserva, reinicie o serviço, aguarde o estado `healthy` em `make status` e execute novamente a consulta `SELECT raw_event` acima, sem repetir o `INSERT`. `make down` preserva o volume `clickhouse_data`; `make reset CONFIRM_RESET=yes` também o apaga.

**[OK] Card 4.2 — Integração Kafka com ClickHouse**

O script `warehouse/clickhouse/002_kafka_ingest.sql` cria a tabela de consumo `raw.kafka_cdc_events` com o formato `JSONAsString`, preservando o envelope CDC completo em `raw_event`. A materialized view `raw.kafka_cdc_events_mv` copia cada evento para `raw.cdc_events` e mapeia as colunas virtuais `_topic`, `_partition` e `_offset` para os metadados da tabela persistente. Não há transformação nem regra de negócio nesta etapa.

O consumer usa o grupo persistente e exclusivo `foundation-clickhouse-raw`, independente do grupo `foundation-minio-archiver`. Na primeira execução, um grupo sem offsets lê o backlog disponível; depois, o Kafka mantém os offsets para a retomada após reinícios. O comando `make init-clickhouse-kafka` cria os tópicos necessários se faltarem e aplica idempotentemente a configuração, depois de subir Kafka e ClickHouse.

O Kafka também pode carregar tombstones — mensagens com valor nulo publicadas após o evento CDC de exclusão. O ClickHouse Kafka Engine não grava essas mensagens sem valor na tabela; o evento Debezium de exclusão (`op: "d"`) é mantido, e o MinIO continua sendo o destino que arquiva também os tombstones. Por isso, a contagem bruta no ClickHouse pode ser menor que a do arquivo MinIO por essa diferença de transporte, sem perder o evento de exclusão. Se o último offset de um tópico for um tombstone, o lag reportado pelo grupo ClickHouse pode permanecer em `1` até chegar outra mensagem com valor.

**Concluído quando:** após o snapshot, os eventos CDC com valor aparecem no ClickHouse e no MinIO; uma nova alteração na origem chega aos dois destinos; tópico, partição e offset permitem rastrear cada evento. O lag pode ser verificado no grupo ClickHouse, e reiniciar ClickHouse não deve recriar o grupo nem reiniciar offsets já confirmados.

#### Validar o Card 4.2

Com `.env` configurado, inicie os serviços e aplique os dados e conectores de origem. Se os conectores já estiverem registrados, os comandos `register` atualizam a mesma configuração:

```bash
make up
make seed
make register-postgres-cdc
make register-mysql-cdc
make init-clickhouse-kafka
make start-archiver
make status
```

Confirme que existem eventos dos dois tópicos e que o envelope foi preservado:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT kafka_topic, count() AS events, min(kafka_offset) AS first_offset, max(kafka_offset) AS last_offset FROM raw.cdc_events WHERE kafka_topic IN ('\''cdc.public.orders'\'', '\''cdc.foundation_source.customers'\'') GROUP BY kafka_topic ORDER BY kafka_topic"'

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT kafka_topic, kafka_partition, kafka_offset, raw_event FROM raw.cdc_events ORDER BY ingested_at DESC LIMIT 5 FORMAT Vertical"'
```

Verifique o lag e os offsets confirmados do grupo dedicado. Aguarde o processamento se houver lag:

```bash
docker compose -p data-foundation --env-file .env exec -T kafka \
  /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9092 \
  --describe --group foundation-clickhouse-raw
```

Para validar uma alteração nova nos dois destinos, insira um cliente sintético com um `customer_id` ainda não usado (o exemplo usa `9998`):

```bash
docker compose -p data-foundation --env-file .env exec -T mysql sh -ec \
  'MYSQL_PWD="$MYSQL_PASSWORD" mysql --user="$MYSQL_USER" --database="$MYSQL_DATABASE" -e "INSERT INTO customers (customer_id, tenant_id, display_name, email, created_at, updated_at) VALUES (9998, '\''tenant-alpha'\'', '\''Cliente CDC ClickHouse'\'', '\''cdc-clickhouse@example.invalid'\'', CURRENT_TIMESTAMP(6), CURRENT_TIMESTAMP(6))"'
```

Aguarde o evento no ClickHouse e confirme que a coluna `email` não foi capturada:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT kafka_topic, kafka_partition, kafka_offset, raw_event FROM raw.cdc_events WHERE kafka_topic = '\''cdc.foundation_source.customers'\'' AND JSONExtractInt(raw_event, '\''after'\'', '\''customer_id'\'') = 9998 ORDER BY kafka_offset DESC LIMIT 1 FORMAT Vertical"'
```

Confirme que o arquivador continuou ativo e que os objetos permanecem válidos:

```bash
make archive-list
make archive-validate
```

Localize em `archive-list` o objeto cujo intervalo de offsets inclui o offset retornado pelo ClickHouse e leia-o para confirmar que contém `customer_id` `9998`:

```bash
make archive-read OBJECT=<chave-do-objeto> | grep -F '"customer_id":9998'
```

Para restaurar os dados de origem ao estado anterior, exclua o cliente sintético. O evento `op: "d"` também deve aparecer no ClickHouse; o histórico CDC correspondente continua preservado no ClickHouse e no MinIO:

```bash
docker compose -p data-foundation --env-file .env exec -T mysql sh -ec \
  'MYSQL_PWD="$MYSQL_PASSWORD" mysql --user="$MYSQL_USER" --database="$MYSQL_DATABASE" -e "DELETE FROM customers WHERE customer_id = 9998"'
```

Para testar retomada, pare e suba apenas o ClickHouse com `docker compose -p data-foundation --env-file .env restart clickhouse`; após ficar `healthy`, consulte novamente `raw.cdc_events` e verifique o grupo. Os offsets confirmados devem ser retomados sem duplicar o evento de teste nem afetar o consumer MinIO.

**[OK] Card 4.3 — Replay do MinIO para uma área analítica isolada**

O comando `capture/archiver/replay_archive.py` lê somente objetos selecionados do bucket `raw` no MinIO e grava os eventos nas tabelas do database `replay`, separado de `raw.cdc_events`, que recebe o fluxo Kafka contínuo. `warehouse/clickhouse/003_replay.sql` cria `replay.cdc_events` e o registro persistente `replay.processed_objects`. Cada execução recebe um `REPLAY_TARGET` para manter replays independentes dentro dessa área isolada.

A chave lógica da tabela de eventos é `REPLAY_TARGET` + tópico + partição + offset; `ReplacingMergeTree` e consultas com `FINAL` garantem a visão deduplicada. Antes de inserir, o comando compara os offsets existentes e só grava eventos ausentes; se o processo falhar após gravar eventos mas antes de registrar o objeto, uma nova execução retoma sem duplicá-los. Depois da inserção, o objeto e sua contagem são registrados em `replay.processed_objects`; objetos já registrados são ignorados em reexecuções. O registro e os eventos sobrevivem a reinícios do ClickHouse.

O replay preserva também tombstones: `kafka_key` guarda a chave serializada, `raw_event` fica `NULL` e `is_tombstone` vale `1`. Para eventos com valor, `raw_event` contém o JSON do valor CDC. O comando valida gzip, JSON Lines e metadados do arquivo antes de gravar; não consulta PostgreSQL/MySQL nem Kafka, não publica mensagens e não altera objetos no MinIO.

**Concluído quando:** é possível reconstruir os eventos de um conjunto escolhido de objetos em um destino vazio, repetir o mesmo comando sem duplicar registros e obter a mesma quantidade de eventos que consta no arquivo.

#### Validar o Card 4.3

Com ClickHouse e MinIO saudáveis, escolha uma chave `.jsonl.gz` retornada por `make archive-list` e inicialize a área de replay:

```bash
make init-clickhouse-replay
make archive-list
```

Reproduza o objeto em um destino isolado. Substitua o exemplo por uma chave realmente listada:

```bash
make replay-archive \
  OBJECT=mysql/cdc.foundation_source.customers/partition=0/offsets=13-14.jsonl.gz \
  REPLAY_TARGET=card43-validacao
```

O resultado informa quantos eventos foram inseridos. Consulte a quantidade deduplicada e o registro do objeto:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT replay_target, count() AS events, countIf(is_tombstone = 1) AS tombstones FROM replay.cdc_events FINAL WHERE replay_target = '\''card43-validacao'\'' GROUP BY replay_target"'

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT object_key, event_count FROM replay.processed_objects FINAL WHERE replay_target = '\''card43-validacao'\''"'
```

Repita exatamente o comando de replay com o mesmo target e objeto. O resultado deve indicar `already_processed`, e a contagem em `replay.cdc_events FINAL` deve permanecer igual à quantidade reportada pelo arquivo. Para confirmar o isolamento, reproduza o mesmo objeto com outro `REPLAY_TARGET` e confirme que cada destino apresenta sua própria contagem. Reiniciar o ClickHouse e repetir a consulta também deve preservar os registros e o controle de objetos processados. O replay não inicia o arquivador nem acessa os tópicos Kafka; ele requer apenas ClickHouse e MinIO ativos.

### Epic 5 — Transformação e publicação com dbt

**Camada conceitual:** 3 — Transformação e publicação. **Foco:** aplicar definições explícitas de negócio e publicar conjuntos estáveis para consumo.

Esta camada transforma os eventos brutos em dados organizados e métricas com significado para o negócio. O **dbt Core** será usado para declarar essas transformações em modelos SQL versionáveis, explicitar as dependências entre eles e executar testes de qualidade. Assim, regras como o que conta como pedido pago ficam documentadas e reproduzíveis, em vez de espalhadas por consultas ou painéis. O dbt não captura mudanças das origens nem substitui o armazenamento bruto; ele lê os dados já disponíveis no ClickHouse e constrói os conjuntos derivados.

O adaptador **`dbt-clickhouse`** conecta o dbt ao ClickHouse e permite que os modelos sejam compilados e executados nesse banco. O **ClickHouse** é, portanto, a fonte dos eventos brutos e o destino das tabelas transformadas. Essa separação mantém os bancos transacionais fora do caminho analítico: as consultas e regras desta camada operam sobre `raw` ou sobre a área isolada de replay, sem ler diretamente PostgreSQL ou MySQL.

Os modelos serão separados em três grupos com responsabilidades distintas: **`staging`** interpreta e normaliza os envelopes CDC; **`business`** aplica regras e combina entidades conforme o cenário; **`published`** apresenta tabelas e métricas estáveis para consumo pela camada seguinte. A seleção configurável entre os dados contínuos de `raw` e os dados reconstruídos por replay permite executar a mesma transformação sobre ambas as entradas, validar uma reconstrução e comparar resultados sem duplicar regras de negócio.

**[OK] Card 5.1 — Projeto dbt e conexão com ClickHouse**

O projeto dbt Core está em `transform/dbt` e usa `dbt-clickhouse` para se conectar ao ClickHouse pela rede interna do Docker. O container do dbt está no perfil Compose `tools`; ele só depende do ClickHouse e não conecta a PostgreSQL, MySQL, Kafka ou MinIO. O perfil e as credenciais são lidos de variáveis de ambiente e não ficam gravados no projeto dbt.

O projeto declara `raw.cdc_events` como fonte lógica `source('cdc', 'cdc_events')`. `DBT_SOURCE_DATABASE` seleciona o database de origem e aceita `raw` ou `replay`; a fonte é definida uma única vez para que os próximos modelos possam consumir qualquer uma dessas áreas. Os diretórios `models/staging`, `models/business` e `models/published` reservam a separação por responsabilidade que será preenchida nos cards seguintes. O database `analytics` é o destino dos futuros modelos dbt.

Os comandos `make dbt-debug`, `make dbt-compile` e `make dbt-sources` validam, respectivamente, o perfil/conexão, a compilação e a presença da fonte no projeto.

**Concluído quando:** `dbt debug` conecta ao ClickHouse, `dbt compile` conclui e `dbt ls --resource-type source` lista a fonte `cdc.cdc_events`.

#### Validar o Card 5.1

Com a stack iniciada e o arquivo `.env` criado:

```bash
make config
make dbt-debug
make dbt-compile
make dbt-sources
```

`dbt-debug` deve terminar com `Connection test: [OK]`; `dbt-compile` deve concluir sem erro; `dbt-sources` deve listar `source:data_foundation.cdc.cdc_events`. Para validar a seleção da área de replay, inicialize-a, compile com a variável temporariamente sobrescrita e confira a relação resolvida no manifesto:

```bash
make init-clickhouse-replay
DBT_SOURCE_DATABASE=replay make dbt-compile
python3 -c 'import json; source=next(iter(json.load(open("transform/dbt/target/manifest.json"))["sources"].values())); print(source["relation_name"]); assert source["schema"] == "replay"'
```

O comando deve imprimir `` `replay`.`cdc_events` ``. A sobrescrita vale apenas para essa execução; as execuções normais continuam usando `DBT_SOURCE_DATABASE=raw` do `.env`.

**[OK] Card 5.2 — Estado atual de clientes e pedidos**

Os modelos `stg_customers` e `stg_orders` transformam os envelopes CDC em uma linha por chave com o estado atual. O modelo efêmero `stg_cdc_events` centraliza a leitura da fonte e os metadados comuns. Eventos Debezium `r` do snapshot são tratados como estado inicial; para cada chave, o ranking usa o timestamp do evento de origem e, em caso de empate, partição e offset Kafka. Eventos `d` participam do ranking como marcadores de exclusão e só são removidos depois de determinar o evento mais recente, evitando que um estado antigo volte a aparecer. Tombstones Kafka, que não têm payload, não representam uma alteração adicional de estado e são ignorados.

Os campos são normalizados: timestamps do MySQL, serializados como microssegundos desde Unix, e timestamps ISO do PostgreSQL viram `DateTime64` em UTC; `total_amount` vira decimal de duas casas. Os modelos mantêm `tenant_id` e apenas os campos necessários, sem selecionar nem propagar `email`. Quando a origem é `replay`, `DBT_REPLAY_TARGET` limita a leitura a um único target, para não misturar reprocessamentos diferentes.

**Concluído quando:** os modelos representam o estado atual após snapshot, inserção, atualização e exclusão; cada chave tem no máximo um registro ativo; timestamps e valores monetários têm tipos normalizados; nenhuma consulta dos modelos encontra `email`.

#### Validar o Card 5.2

Com `DBT_SOURCE_DATABASE=raw` no `.env`, execute os modelos de staging:

```bash
make dbt-run-staging
```

Confirme as quantidades e que nenhum `customer_id` ou `order_id` aparece mais de uma vez:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT '\''customers'\'' AS model, count() AS rows FROM analytics.stg_customers UNION ALL SELECT '\''orders'\'', count() FROM analytics.stg_orders"'

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT customer_id, count() AS duplicate_rows FROM analytics.stg_customers GROUP BY customer_id HAVING count() > 1 UNION ALL SELECT order_id, count() FROM analytics.stg_orders GROUP BY order_id HAVING count() > 1"'
```

A primeira consulta deve retornar linhas para os dois modelos. A segunda não deve retornar registros. Valide o tratamento de exclusão e a ausência do campo proibido:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT count() AS deleted_customer_rows FROM analytics.stg_customers WHERE customer_id IN (9001, 9901, 9998)"'

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT database, table, name FROM system.columns WHERE database = '\''analytics'\'' AND table IN ('\''stg_customers'\'', '\''stg_orders'\'') AND name = '\''email'\''"'
```

O cliente de teste excluído não deve aparecer; a consulta do catálogo não deve retornar colunas `email`. Para executar sobre um replay isolado, inicialize a área e informe um target existente ao executar os modelos:

```bash
make init-clickhouse-replay
DBT_SOURCE_DATABASE=replay DBT_REPLAY_TARGET=card43-live make dbt-run-staging
```

O target selecionado não deve incluir eventos de outros replays. Para voltar aos dados contínuos, execute `DBT_SOURCE_DATABASE=raw make dbt-run-staging`; `raw` também é o padrão do Compose quando a variável não está definida.

**[OK] Card 5.3 — Modelo de negócio e contrato publicado**

O modelo `business.business_orders` combina o estado atual dos pedidos e clientes por `tenant_id` e `customer_id`, evitando relacionar registros de tenants diferentes. O modelo publicado `published.daily_paid_orders` agrega os pedidos pelo `tenant_id` e pelo dia UTC de `created_at`, incluindo somente pedidos cujo estado atual é `paid`. `paid_order_count` contém a contagem e `paid_order_amount` contém a soma de `total_amount`.

O database `published` é criado por `warehouse/clickhouse/005_published.sql`. O projeto dbt usa um macro de nome de schema para materializar o modelo no database solicitado, em vez de prefixá-lo com `analytics`; assim, a relação final é exatamente `published.daily_paid_orders`. As descrições do modelo e das colunas ficam em YAML junto dos modelos. A tabela publicada contém apenas `tenant_id`, dia, contagem e valor, sem dados pessoais desnecessários.

O comando `make dbt-run-publication` executa os modelos de negócio e publicação; pode ser repetido após uma mudança CDC para atualizar a tabela.

**Concluído quando:** a métrica calculada corresponde aos dados seed conhecidos, uma alteração de status reflete no indicador após rodar dbt e o schema publicado não contém dados pessoais desnecessários.

#### Validar o Card 5.3

Com `DBT_SOURCE_DATABASE=raw` no `.env`, execute os modelos:

```bash
make dbt-run-staging
make dbt-run-publication
```

Consulte a tabela publicada e compare com os valores esperados dos seeds:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT tenant_id, order_day, paid_order_count, paid_order_amount FROM published.daily_paid_orders ORDER BY tenant_id, order_day FORMAT TSVWithNames"'
```

Com os seeds atuais, o resultado esperado são quatro linhas: `tenant-alpha` em 2026-02-01 com 1 pedido e 149.90; `tenant-alpha` em 2026-02-02 com 1 pedido e 220.50; `tenant-beta` em 2026-02-03 com 1 pedido e 510.00; e `tenant-beta` em 2026-02-04 com 1 pedido e 89.95. Pedidos `pending` não devem aparecer.

Confirme o grão e que o contrato publicado não expõe outras colunas:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT tenant_id, order_day, count() AS rows FROM published.daily_paid_orders GROUP BY tenant_id, order_day HAVING count() > 1"'

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "DESCRIBE TABLE published.daily_paid_orders"'
```

A consulta de duplicidade não deve retornar linhas; a tabela deve conter somente `tenant_id`, `order_day`, `paid_order_count` e `paid_order_amount`. Para validar a atualização de uma métrica, altere o status de um pedido de `pending` para `paid` na origem PostgreSQL conforme os passos do Card 2.1, aguarde o CDC chegar a `raw.cdc_events`, e rode novamente `make dbt-run-staging` e `make dbt-run-publication`. O total do dia/tenant correspondente deve aumentar pelo `total_amount` do pedido; ao reverter a alteração e rodar dbt novamente, o indicador deve voltar ao valor anterior.

**[OK] Card 5.4 — Testes de qualidade e contrato**

Os arquivos YAML do projeto declaram testes dbt para exigir que o status em `stg_orders` não seja nulo e pertença a `pending` ou `paid`, e para exigir `tenant_id`, `order_day`, contagem e valor não nulos na tabela publicada. Testes singulares verificam explicitamente que `tenant_id` está preenchido, que o grão (`tenant_id` + `order_day`) é único e que cada pedido atual do staging tem um cliente correspondente no mesmo tenant.

O comando `make dbt-test` executa `dbt test`. Uma violação faz o dbt retornar código diferente de zero e identifica o modelo/regra no resultado do teste.

**Concluído quando:** os testes passam com os dados seed; remover ou corromper um campo obrigatório faz a validação falhar com mensagem que identifica o modelo e a regra violada.

#### Validar o Card 5.4

Execute os modelos e os testes:

```bash
make dbt-run-staging
make dbt-run-publication
make dbt-test
```

O comando deve terminar com todos os testes `PASS`. Para conferir que a validação explícita de tenant também falha quando encontra um tenant vazio, insira temporariamente uma linha inválida e execute apenas esse teste:

> **Atenção:** neste teste negativo, `FAIL 1` e código de saída `1` são esperados. `Got 1 result` confirma que a regra detectou a linha inválida; isso não indica que a implementação do teste esteja quebrada.

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery' <<'SQL'
INSERT INTO published.daily_paid_orders
    (tenant_id, order_day, paid_order_count, paid_order_amount)
VALUES
    ('', toDate('2099-01-01'), 1, 1);
SQL

docker compose -p data-foundation --env-file .env --profile tools run --rm dbt \
  test --select assert_daily_paid_orders_has_tenant_id
```

Esse teste deve falhar com código de saída diferente de zero e identificar `assert_daily_paid_orders_has_tenant_id`. Após a validação negativa, recrie a publicação para remover a linha temporária:

```bash
make dbt-run-publication
```

### Epic 6 — Consumo analítico e isolamento

**Camada conceitual:** 4 — Consumo analítico. **Foco:** disponibilizar os dados publicados a pessoas e aplicações, aplicando também as preocupações transversais de acesso e isolamento entre clientes.

Esta camada transforma os dados publicados em informações que possam ser consultadas e usadas para apoiar decisões. O Metabase Open Source oferece uma interface local para explorar os indicadores e montar painéis sem criar uma aplicação de BI própria. Ele consulta a tabela publicada no ClickHouse, onde as regras de negócio já foram centralizadas pelo dbt; assim, o painel apresenta os resultados sem recalcular por conta própria o que significa um pedido pago ou como agregar os valores.

O usuário de conexão do Metabase terá somente permissão de leitura nos objetos de `published`. Isso limita o impacto de consultas e impede que o painel acesse dados brutos ou altere o warehouse. No Card 6.1, o filtro por `tenant_id` serve para explorar e comparar os resultados por cliente no painel interno; sozinho, esse filtro não é uma fronteira de segurança.

O tenant representa cada cliente/organização atendido pelo cenário. Como os dados de vários tenants compartilham as mesmas tabelas, o Card 6.2 testa a separação no próprio ClickHouse por meio de usuários e políticas de linha: cada usuário de teste deve enxergar somente o tenant autorizado, mesmo consultando a tabela sem informar um filtro. Isso simula uma regra de acesso no motor analítico, não um produto multi-tenant completo: o protótipo não terá autenticação de clientes nem exposição externa.

**[OK] Card 6.1 — Metabase e painel interno**

Adicionar Metabase Open Source ao Compose com armazenamento persistente para sua configuração. Conectar o Metabase ao ClickHouse usando um usuário somente leitura com acesso apenas aos objetos `published`.

Criar um painel de demonstração com contagem de pedidos pagos e valor total por dia, com filtro por tenant. O painel deve consultar os modelos publicados, não reconstruir regras de negócio em expressões próprias.

**Concluído quando:** o painel abre localmente, apresenta os valores esperados e o usuário de conexão não consegue ler `raw` nem alterar dados no ClickHouse.

#### Validar o Card 6.1

Suba a stack e execute dbt para garantir que a tabela publicada existe:

```bash
make up
make seed
make validate-seeds
make configure-postgres-cdc
make register-postgres-cdc
make configure-mysql-cdc
make register-mysql-cdc
make init-clickhouse-kafka
make start-archiver
make dbt-run-publication
make configure-metabase-user
```

Abra <http://localhost:3000>. Na primeira execução, crie a conta administrativa local do Metabase. Depois, adicione um banco de dados:

- Engine: `ClickHouse`
- Nome: `Data Foundation`
- Host: `clickhouse`
- Porta: `8123`
- Database: `published`
- Username: o valor de `METABASE_CLICKHOUSE_USER` no `.env`
- Password: o valor de `METABASE_CLICKHOUSE_PASSWORD` no `.env`
- Security: desativada, pois a conexão é exclusivamente pela rede Docker local

No menu do Metabase, crie uma pergunta baseada na tabela `published.daily_paid_orders`. Use as colunas diretamente: sem SQL próprio, soma `paid_order_amount`, conte `paid_order_count` e agrupe por `order_day` e `tenant_id`. Adicione um filtro opcional por `tenant_id` e monte um dashboard com os resultados esperados dos seeds. A porta pode ser alterada pela variável `METABASE_PORT`.

Confirme que o usuário Metabase não possui acesso ao banco bruto nem permite escrita:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$METABASE_CLICKHOUSE_USER" --password "$METABASE_CLICKHOUSE_PASSWORD" --query "SELECT tenant_id, order_day, paid_order_count, paid_order_amount FROM published.daily_paid_orders ORDER BY tenant_id, order_day FORMAT TSVWithNames"'

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$METABASE_CLICKHOUSE_USER" --password "$METABASE_CLICKHOUSE_PASSWORD" --query "SELECT count() FROM raw.cdc_events"'

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user "$METABASE_CLICKHOUSE_USER" --password "$METABASE_CLICKHOUSE_PASSWORD" --query "INSERT INTO published.daily_paid_orders VALUES ('\''tenant-invalid'\'', today(), 1, 1)"'
```

O primeiro comando deve mostrar as quatro linhas esperadas. O segundo deve terminar com acesso negado. O terceiro deve falhar por `readonly` ou por ausência de privilégio; a tabela publicada não deve receber uma linha inválida.

**[OK] Card 6.2 — Validação de isolamento entre tenants**

Criar no ClickHouse papéis/usuários de demonstração por tenant e políticas de linha que restrinjam consultas à respectiva `tenant_id`. Validar cada usuário diretamente no ClickHouse com consultas que tentem acessar registros de ambos os tenants.

Manter o usuário do Metabase como consumidor interno de leitura da área publicada. Documentar que o protótipo não implementa login de cliente nem autoriza acesso externo; a validação de isolamento deste card é feita no motor analítico.

**Concluído quando:** cada usuário de teste só enxerga as linhas do tenant permitido, consultas sem tenant não expõem dados de outro tenant para esses usuários e as políticas são reproduzíveis após reinício do ClickHouse.

#### Validar o Card 6.2

Configure os usuários e as políticas de linha após publicar os dados:

```bash
make dbt-run-publication
make configure-tenant-isolation
```

O comando cria um usuário, um papel e uma política para `tenant-alpha` e outro conjunto para `tenant-beta`. As credenciais ficam em:

```text
TENANT_ALPHA_CLICKHOUSE_USER
TENANT_ALPHA_CLICKHOUSE_PASSWORD
TENANT_BETA_CLICKHOUSE_USER
TENANT_BETA_CLICKHOUSE_PASSWORD
```

Valide o usuário de `tenant-alpha`:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user tenant_alpha --password tenant_alpha_local_only --query "SELECT tenant_id, order_day, paid_order_count, paid_order_amount FROM published.daily_paid_orders ORDER BY tenant_id, order_day FORMAT TSVWithNames"'

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user tenant_alpha --password tenant_alpha_local_only --query "SELECT DISTINCT tenant_id FROM published.daily_paid_orders"'
```

Os dois comandos devem retornar somente `tenant-alpha`. Valide o usuário de `tenant-beta`:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user tenant_beta --password tenant_beta_local_only --query "SELECT tenant_id, order_day, paid_order_count, paid_order_amount FROM published.daily_paid_orders ORDER BY tenant_id, order_day FORMAT TSVWithNames"'

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user tenant_beta --password tenant_beta_local_only --query "SELECT DISTINCT tenant_id FROM published.daily_paid_orders"'
```

Os dois comandos devem retornar somente `tenant-beta`. Uma consulta explícita a outro tenant também deve ser vazia:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user tenant_alpha --password tenant_alpha_local_only --query "SELECT * FROM published.daily_paid_orders WHERE tenant_id = '\''tenant-beta'\''"'
```

Confirme que a política também impede leitura bruta e escrita:

```bash
docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user tenant_alpha --password tenant_alpha_local_only --query "SELECT count() FROM raw.cdc_events"'

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user tenant_alpha --password tenant_alpha_local_only --query "INSERT INTO published.daily_paid_orders VALUES ('\''tenant-alpha'\'', today(), 1, 1)"'
```

Ambas devem ser negadas. Reinicie o ClickHouse e aplique novamente o setup para confirmar persistência e reprodução:

```bash
docker compose -p data-foundation --env-file .env restart clickhouse
make configure-tenant-isolation

docker compose -p data-foundation --env-file .env exec -T clickhouse sh -ec \
  'clickhouse-client --user tenant_alpha --password tenant_alpha_local_only --query "SELECT DISTINCT tenant_id FROM published.daily_paid_orders"'
```

### Epic 7 — Operação local e validação ponta a ponta

**Foco transversal:** operar e validar a integração das Camadas 1–4 em conjunto; este epic não representa uma camada de dados específica.

Este epic não adiciona uma nova camada de dados: ele torna o fluxo inteiro reproduzível, verificável e recuperável no ambiente local. Cada componente operacional tem um papel complementar:

- **Docker Compose** mantém os serviços, redes, volumes e verificações de saúde definidos de forma reproduzível; é a forma de iniciar e inspecionar a stack sem depender de um orquestrador externo.
- **Makefile** oferece comandos consistentes para as operações frequentes e ajuda a explicitar a ordem entre elas, reduzindo a necessidade de lembrar comandos longos e detalhes de cada ferramenta. Ele coordena as etapas, mas não é um scheduler: captura CDC continua e dbt é executado sob demanda.
- **Script de validação ponta a ponta** verifica contratos observáveis entre as camadas com dados sintéticos — da captura até o painel — e identifica a etapa que falhou. Isso valida a integração, além de provar isoladamente que cada serviço iniciou.
- **Kafka e Debezium Connect** são exercitados para confirmar a captura e o transporte das mudanças; o arquivador e o **MinIO** verificam a persistência do histórico e a retomada do consumo; o **ClickHouse** recebe os dados para consulta, enquanto **dbt** reconstrói e testa as métricas publicadas. O **Metabase** é o ponto de consumo final a validar.
- **Offsets, objetos imutáveis e replay** permitem testar recuperação sem buscar os dados novamente nas origens: eventos não confirmados podem ser reprocessados, o arquivo bruto preserva o histórico e o replay reconstrói uma área isolada para comparar os resultados publicados.

**[OK] Card 7.1 — Comandos operacionais e ordem de execução**

Completar o `Makefile` com comandos para subir e verificar a stack, aplicar seeds, registrar/verificar conectores, iniciar o arquivador, executar `dbt build` e executar a validação ponta a ponta. Cada comando deve falhar explicitamente e retornar código diferente de zero quando uma dependência ou etapa falhar.

Documentar a ordem de primeira execução e de execução diária. Não adicionar scheduler nesta etapa: a captura CDC é contínua; o arquivamento roda como consumidor local; dbt é acionado sob demanda.

**Concluído quando:** uma pessoa consegue seguir apenas os comandos e instruções do README para subir a stack, processar os dados e consultar o painel, sem configurar serviços externos.

#### Operação da stack

Configure o arquivo local de ambiente e valide a definição antes de iniciar os serviços:

```bash
cp .env.example .env
make config
make up
make check-stack
```

`make status` mostra o estado atual dos containers; `make check-stack` falha se algum serviço principal estiver ausente, parado ou sem healthcheck saudável.

Na primeira execução, prepare as fontes, a ingestão contínua e o arquivamento nesta ordem:

```bash
make seed
make validate-seeds
make init-clickhouse-kafka
make register-postgres-cdc
make register-mysql-cdc
make verify-connectors
make start-archiver
```

Os conectores mantêm a captura CDC ativa; o arquivador também permanece em execução como consumidor local. Aguarde os eventos de snapshot chegarem ao ClickHouse e ao MinIO antes de construir a publicação:

```bash
make dbt-build
make configure-metabase-user
make configure-tenant-isolation
```

`make dbt-build` executa `dbt build`, incluindo modelos e testes. Na primeira utilização do Metabase, crie a conta administrativa e configure a conexão e o painel conforme a validação do Card 6.1.

Na operação diária, não reaplique os seeds: isso publicaria alterações adicionais nas origens. Verifique os serviços e conectores, valide o arquivo e execute dbt sob demanda, depois que novas alterações CDC tiverem sido consumidas:

```bash
make check-stack
make verify-connectors
make archive-validate
make dbt-build
make validate-e2e
```

`make validate-e2e` exercita o fluxo integrado com os dados sintéticos. Para encerrar apenas o consumidor de arquivo, use `make stop-archiver`; para parar a stack sem remover os dados, use `make down`.

**[OK] Card 7.2 — Validação ponta a ponta**

Criar `scripts/validate_e2e.py` para validar, com dados sintéticos:

1. snapshot inicial de clientes e pedidos;
2. presença de eventos no Kafka, no arquivo bruto do MinIO e na tabela bruta do ClickHouse;
3. ausência de `email` em todos os destinos analíticos;
4. execução de `dbt build` e sucesso dos testes;
5. publicação dos indicadores esperados para cada tenant;
6. isolamento das consultas usando os usuários de teste;
7. atualização do indicador após alterar um pedido na origem.

O script deve imprimir resultado `PASS`/`FAIL` por etapa e encerrar com erro se qualquer requisito falhar. Usar apenas os dados seed; não depender de serviços na internet.

**Concluído quando:** a validação passa desde uma stack recém-iniciada e identifica claramente em qual camada ocorreu uma falha.

#### Validar o Card 7.2

Com a stack saudável, os dois conectores em `RUNNING`, o arquivador ativo e o isolamento de tenants configurado, execute os testes locais e a validação integrada:

```bash
make test-e2e
make validate-e2e
```

O validador confirma os snapshots seed nos bancos de origem, em eventos Kafka `op=r`, no MinIO e em `raw.cdc_events`; executa `dbt build` e verifica os testes, os indicadores esperados, a ausência de `email` e o isolamento dos usuários de cada tenant.

Para testar a atualização, o script muda temporariamente o pedido seed `5002` de `pending` para `paid`, aguarda o evento CDC, reconstrói os modelos e confirma o aumento do indicador. Ao final, restaura o status e o timestamp originais e executa dbt novamente para deixar a publicação nos valores seed. Se ocorrer uma falha durante a mutação, a restauração também é tentada e qualquer falha de limpeza é reportada.

**[OK] Card 7.3 — Falhas, recuperação e reconstrução**

#### Recuperar os conectores após reiniciar Kafka Connect

```bash
docker compose -p data-foundation --env-file .env restart connect
# aguarde o serviço ficar healthy: docker compose -p data-foundation --env-file .env ps connect
make verify-connectors
```

O serviço pode levar alguns segundos para voltar. Aguarde o healthcheck ficar `healthy` antes de executar `make verify-connectors`; os conectores e suas tasks devem aparecer como `RUNNING`.

#### Recuperar o arquivamento após uma pausa

```bash
make archive-report
make stop-archiver
make validate-e2e
make start-archiver
make archive-validate
make archive-report
```

Durante a pausa, `make validate-e2e` gera no Kafka as alterações temporárias `paid` e `pending` do pedido seed `5002`, espera a ingestão no ClickHouse e restaura a origem e a publicação. Após retomar o arquivador, confira que o maior offset de `cdc.public.orders` avançou no relatório; use `make archive-list` e `make archive-read OBJECT="CAMINHO_DO_OBJETO"` (substitua pelo caminho listado) para inspecionar os registros recuperados. `make archive-validate` verifica gzip, JSON Lines e offsets de todos os objetos. O arquivador grava o objeto imutável no MinIO antes de confirmar offsets; uma falha de confirmação pode ser repetida sem criar conteúdo divergente.

#### Recuperar o ClickHouse e reconstruir a publicação

```bash
docker compose -p data-foundation --env-file .env stop clickhouse
docker compose -p data-foundation --env-file .env up -d --wait clickhouse
make check-stack
make dbt-build
make validate-e2e
```

Após corrigir um modelo em `transform/dbt/models/`, execute novamente `make dbt-build` e `make validate-e2e` para validar modelos, testes e métricas publicadas. A validação E2E confirma também que os seeds foram restaurados.

#### Reconstruir a partir do MinIO

```bash
make validate-replay
```

Esse comando reproduz os objetos MinIO em um target isolado do ClickHouse, repete o replay para testar idempotência, executa dbt sobre a reconstrução, compara as métricas com a publicação anterior e injeta duplicatas para confirmar que a saída não muda. Ao final, reconstrói e valida novamente a publicação `raw`; o replay não consulta as origens.

Testes automatizados dos caminhos de retry, conectores e validador E2E:

```bash
make test-archiver
make test-connectors
make test-e2e
```

**Validado:** reinício de Connect com ambos os conectores/tasks em `RUNNING`; eventos `paid` e `pending` recuperados pelo arquivador após a pausa; ClickHouse reiniciado e saudável; `dbt build` com 13/13 etapas; E2E em 7/7 etapas; replay com equivalência e estabilidade a duplicatas; 33 objetos/94 eventos MinIO validados.