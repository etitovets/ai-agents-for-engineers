# Architecture overview

Status: draft. Source of truth: code in `src/news_pipeline/`, `docker-compose.yml`, `db/init.sql`.

## Flow

```mermaid
flowchart LR
    rss["RSS feeds, any language (RIA, TASS, Kommersant, BBC)"] -->|"httpx GET, timeout + UA"| monitor
    subgraph monitorSvc [monitor container]
        monitor["poller: fetch + parse"] --> dedup["SeenStore (SQLite)"]
        dedup -->|"new items"| publisher["publisher (confirms)"]
    end
    publisher -->|"persistent JSON, message_id=sha256(link)"| queue["RabbitMQ news.incoming (durable)"]
    queue --> worker
    subgraph workerSvc [worker container]
        worker["handle_news"] --> detect["language detection (py3langid)"]
        detect -->|"ru / en"| ner["language model (ru_core_news_sm / en_core_web_sm)"]
        detect -->|"other or low confidence"| xx["fallback xx_ent_wiki_sm"]
        ner --> labels["normalize labels PER/ORG/LOC/MISC"]
        xx --> labels
        labels --> repo["NewsRepository (1 transaction)"]
    end
    repo --> pg[("PostgreSQL news / entities")]
    publisher -.->|"after confirm: mark_seen"| dedup
```

Triggers for a poll: once at monitor startup, then every `POLL_INTERVAL_SECONDS` (300s),
and on demand via `POST /refresh`. All polls are serialized by one `asyncio.Lock`.

## Components

| Component | Container | Tech | Responsibility |
|-----------|-----------|------|----------------|
| RabbitMQ | `news-rabbitmq` | `rabbitmq:3-management`, ports 5672/15672 | Durable queue, at-least-once delivery |
| PostgreSQL | `news-postgres` | `postgres:16`, port 5432 | `news`, `entities`; schema from `db/init.sql` |
| Monitor | `news-monitor` | FastAPI, uvicorn, FastStream `RabbitBroker`, httpx, feedparser, aiosqlite | Poll, dedup, publish, HTTP API on 8000 |
| Worker | `news-worker` | FastStream, py3langid, spaCy `ru_core_news_sm` / `en_core_web_sm` / `xx_ent_wiki_sm`, asyncpg | Consume, detect language, NER, persist; metrics exporter on 9100 |

The pipeline is language-agnostic: the monitor parses any RSS feed, and the worker picks
an NER model per article. Details: `src/news_pipeline/worker/AGENTS.md`, "Multilingual NER".

Code-level boundaries:

```
news_pipeline/
  config.py, schemas.py, transport.py   <- shared contract (both services)
  monitor/                              <- imports shared only
  worker/                               <- imports shared only
```

## Observability

Both services expose Prometheus metrics over HTTP via `prometheus-client`; each uses a private
`CollectorRegistry` (single-process mode, no multiprocess collector).

| Endpoint | Service | Port | Source |
|----------|---------|------|--------|
| `GET /metrics` | monitor | 8000 (`MONITOR_PORT`) | `src/news_pipeline/monitor/metrics.py` |
| `GET /metrics` | worker | 9100 (`WORKER_METRICS_PORT`) | `src/news_pipeline/worker/metrics.py` |

Key series: per-feed fetch outcomes/items/freshness and poll latency in the monitor;
per-attempt outcomes (`stored`/`duplicate`/`invalid`/`ner_error`/`db_error`), NER/DB latency,
entity counts and detected language/model in the worker. Labels are bounded; the worker never
labels by message `source` or article link. Details: `docs/execution-plans/001-metrics.md`.

## Volumes

| Volume | Mounted in | Holds |
|--------|-----------|-------|
| `rabbitmq_data` | rabbitmq | Durable queue + persistent messages |
| `postgres_data` | postgres | Database files |
| `monitor_dedup` | monitor `/data` | `seen.sqlite` dedup state |

## Startup order and resilience

1. `rabbitmq` and `postgres` start with healthchecks (`rabbitmq-diagnostics check_port_connectivity`,
   `pg_isready`).
2. `monitor` waits for healthy rabbitmq; `worker` waits for healthy rabbitmq and postgres.
3. In-process retries on top: monitor retries `broker.connect()`, worker retries
   `asyncpg.create_pool()` (`STARTUP_RETRY_ATTEMPTS` x `STARTUP_RETRY_DELAY_SECONDS`).
4. All services use `restart: unless-stopped`.
5. Monitor declares the queue itself, so publishing works before the worker is up.

## Delivery guarantee

At-least-once delivery + idempotent storage. Duplicates are possible on the wire (crash between
publish and `mark_seen`, requeue after DB error) and are absorbed by `news.link UNIQUE`.
See `data-model.md` and `message-contract.md`.
