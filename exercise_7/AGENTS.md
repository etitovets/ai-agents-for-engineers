# AGENTS.md — Multilingual RSS News NER Pipeline

Event-driven pipeline: polls RSS feeds in **any language**, detects each article's language,
extracts named entities with a matching spaCy model (`ru`, `en`, multilingual `xx` fallback),
stores news + entities in PostgreSQL. Python 3.12, uv, Docker Compose.

```
RSS feeds -> monitor (FastAPI) -> RabbitMQ `news.incoming` -> worker (lang detect + spaCy) -> PostgreSQL
```

## Repo map

| Path | What lives there |
|------|------------------|
| `src/news_pipeline/config.py` | `Settings` (pydantic-settings, env only), `configure_logging()` |
| `src/news_pipeline/schemas.py` | `NewsItem` — the queue message contract |
| `src/news_pipeline/transport.py` | `news_queue()` (durable queue), `message_id_for(link)` = sha256 |
| `src/news_pipeline/monitor/` | RSS fetch/parse, SQLite dedup, publish, HTTP API — see its `AGENTS.md` |
| `src/news_pipeline/worker/` | Consumer, language detection + multilingual NER, Postgres repository — see its `AGENTS.md` ("Multilingual NER") |
| `db/init.sql` | Postgres schema (`news`, `entities`), applied on empty volume only |
| `tests/` | Offline pytest suite (`test_feeds`, `test_monitor`, `test_worker`, `test_repository`) |
| `docker-compose.yml`, `Dockerfile.monitor`, `Dockerfile.worker` | 4 containers: rabbitmq, postgres, monitor, worker |
| `docs/` | Architecture, design decisions, execution plans, tech debt, agent principles |
| `memory/` | Agent session memory: `active-context.md`, `progress.md`, `decisions.md` |
| `README.md` | Human-facing docs, env var table, verification history |

## Boundary rule

`monitor` and `worker` never import each other. They share only `schemas.py`,
`transport.py` and `config.py`. Any change to those three files is a contract change:
read `docs/architecture/message-contract.md` first.

## Commands

```bash
uv sync --all-groups                      # setup (dev + worker groups)
uv run ruff format .                      # format
uv run ruff check .                       # lint
uv run ruff format --check .              # format check (CI-style)
uv run pytest                             # offline tests; 2 DB tests skip without TEST_DATABASE_URL
TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5432/news uv run pytest tests/test_repository.py
docker compose up --build -d              # full stack
curl http://127.0.0.1:8000/health         # {"status":"ok"}
curl -X POST http://127.0.0.1:8000/refresh   # {"new_items": N}
curl http://127.0.0.1:8000/metrics        # monitor Prometheus metrics
curl http://127.0.0.1:9100/metrics        # worker Prometheus metrics
docker compose exec postgres psql -U postgres -d news -c "SELECT count(*) FROM news;"
```

Definition of done for a code change: `ruff format --check`, `ruff check` and `pytest` pass.
Changes to broker, ack or DB behaviour also need a Compose round-trip.

## Invariants (do not break)

1. Monitor marks an item seen **only after** RabbitMQ confirms the publish.
2. Messages are persistent JSON on a durable queue; `message_id = sha256(link)` (retry counter keys on it).
3. Worker writes the news row and its entities in **one transaction**, `ON CONFLICT (link) DO NOTHING`;
   a replay changes nothing.
4. Ack matrix: success/duplicate -> ack; invalid payload -> reject; NER error -> reject;
   DB/other error -> requeue up to `WORKER_MAX_RETRIES`, then reject.
5. All spaCy models are loaded once at startup; inference runs in `asyncio.to_thread`.
   Input is language-agnostic: unknown language -> fallback model, never a reject.
6. One feed failing must not affect other feeds; one bad message must not block the queue.
7. All config via env (`config.py`); no secrets or hosts hardcoded elsewhere.
8. Guarantee is at-least-once + idempotent storage, not exactly-once. Monitor is a single replica.

## Where to read next

| Need | File |
|------|------|
| System flow, containers, volumes | `docs/architecture/overview.md` |
| Tables, keys, dedup layers | `docs/architecture/data-model.md` |
| Queue message fields and compatibility | `docs/architecture/message-contract.md` |
| Why things are the way they are | `docs/design-docs/core-beliefs.md`, `docs/design-docs/broker-choice.md` |
| Current planned work | `docs/execution-plans/` (e.g. `001-metrics.md`) |
| Known problems we are not fixing now | `docs/technical-debt/known-issues.md` |
| How to work in this repo | `docs/principles/agent-workflow.md` |
| Monitor / worker internals | `src/news_pipeline/monitor/AGENTS.md`, `src/news_pipeline/worker/AGENTS.md` |
| Language routing, label map, adding a language | `src/news_pipeline/worker/AGENTS.md` -> "Multilingual NER" |

## Workflow (short)

1. Read this file, the nested `AGENTS.md` of the area you touch, and the linked docs.
2. Plan; for multi-file or contract/schema/ack changes write or update an execution plan.
3. Edit in small slices, matching existing style (ruff, line length 100).
4. Verify with the commands above.
5. Update docs, `known-issues.md`, plan progress and `memory/`.

Stop and ask before changing the message contract, DB schema or ack semantics, before
destructive git commands, and before `docker compose down -v`.
Full rules: `docs/principles/agent-workflow.md`.
