# AGENTS.md — Multilingual RSS News NER Pipeline

Event-driven pipeline: polls RSS feeds in **any language**, detects each article's language,
extracts named entities with a per-language NER model (multilingual fallback), stores news +
entities in PostgreSQL. Services are independently implementable; each service's stack and
commands live in its own `AGENTS.md`.

```
RSS feeds -> monitor -> RabbitMQ `news.incoming` -> worker (language detection + NER) -> PostgreSQL
```

## Repo map

| Path | What lives there |
|------|------------------|
| `src/news_pipeline/monitor/` | Monitor service: RSS fetch/parse, dedup, publish, HTTP API — see its `AGENTS.md` |
| `src/news_pipeline/worker/` | Worker service: consume, language detection + multilingual NER, Postgres writes — see its `AGENTS.md` ("Multilingual NER") |
| `src/news_pipeline/schemas.py`, `transport.py` | Current (Python) implementation of the message contract; source of truth is `docs/architecture/message-contract.md` |
| `src/news_pipeline/config.py` | Current (Python) implementation of env-based settings shared by both services |
| `db/init.sql` | Postgres schema (`news`, `entities`), applied on empty volume only |
| `tests/` | Test suite of the current implementation; per-service files listed in the nested `AGENTS.md` |
| `docker-compose.yml`, `Dockerfile.monitor`, `Dockerfile.worker` | 4 containers (rabbitmq, postgres, monitor, worker); one image per service |
| `docs/` | Architecture, design decisions, execution plans, tech debt, agent principles |
| `memory/` | Agent session memory: `active-context.md`, `progress.md`, `decisions.md` |
| `README.md` | Human-facing docs, env var table, verification history |

## Boundary rule

`monitor` and `worker` never depend on each other's code. They interact only through the broker
using the message contract (JSON fields, `message_id = sha256(link)`, durable queue, persistent
delivery) and through environment variables. In the current implementation `schemas.py`,
`transport.py` and `config.py` are shared, so any change there is a contract change affecting
both services. A service reimplemented in another language must satisfy
`docs/architecture/message-contract.md` and the "External interface" in its `AGENTS.md`.

## Stack commands (language-agnostic, run from the repo root)

```bash
docker compose up --build -d                      # full stack
docker compose ps                                 # container status / health
docker compose logs <service> --tail 50           # monitor | worker | rabbitmq | postgres
docker compose exec postgres psql -U postgres -d news -c "SELECT count(*) FROM news;"
docker compose exec rabbitmq rabbitmqctl list_queues name messages_ready messages_unacknowledged
```

`docker compose down -v` deletes all data: only with the user's consent.
Service build/lint/test/run commands: `src/news_pipeline/<service>/AGENTS.md` -> "Commands".

Definition of done: every service you touched passes the checks in its own "Commands" section.
A change to the shared contract or settings requires both services' checks. Changes to broker,
ack or DB behaviour also need a Compose round-trip with the stack commands above.

## Invariants (do not break)

1. Monitor marks an item seen **only after** RabbitMQ confirms the publish.
2. Messages are persistent JSON on a durable queue; `message_id = sha256(link)` (retry counter keys on it).
3. Worker writes the news row and its entities in **one transaction**, idempotent on `link`;
   a replay changes nothing.
4. Ack matrix: success/duplicate -> ack; invalid payload -> reject; NER error -> reject;
   DB/other error -> requeue up to `WORKER_MAX_RETRIES`, then reject.
5. NER models are loaded once at worker startup; inference must not block message consumption.
   Input is language-agnostic: unknown language -> fallback model, never a reject.
6. One feed failing must not affect other feeds; one bad message must not block the queue.
7. All config via environment variables (names in `README.md`); no secrets or hosts hardcoded.
8. Guarantee is at-least-once + idempotent storage, not exactly-once. Monitor is a single replica.

## Where to read next

| Need | File |
|------|------|
| System flow, containers, volumes | `docs/architecture/overview.md` |
| Tables, keys, dedup layers | `docs/architecture/data-model.md` |
| Queue message fields and compatibility | `docs/architecture/message-contract.md` |
| Why things are the way they are | `docs/design-docs/core-beliefs.md`, `docs/design-docs/broker-choice.md` |
| Current planned work | `docs/execution-plans/` |
| Known problems we are not fixing now | `docs/technical-debt/known-issues.md` |
| How to work in this repo | `docs/principles/agent-workflow.md` |
| Service stack, commands, internals | `src/news_pipeline/monitor/AGENTS.md`, `src/news_pipeline/worker/AGENTS.md` |
| Language routing, label map, adding a language | `src/news_pipeline/worker/AGENTS.md` -> "Multilingual NER" |

## Workflow (short)

1. Read this file, the nested `AGENTS.md` of the service you touch, and the linked docs.
2. Plan; for multi-file or contract/schema/ack changes write or update an execution plan.
3. Edit in small slices, matching the stack and style of the service (its `AGENTS.md`).
4. Verify: the service's "Commands" checks, plus the stack commands when required above.
5. Update docs, `known-issues.md`, plan progress and `memory/`.

Stop and ask before changing the message contract, DB schema or ack semantics, before
destructive git commands, and before `docker compose down -v`.
Full rules: `docs/principles/agent-workflow.md`.
