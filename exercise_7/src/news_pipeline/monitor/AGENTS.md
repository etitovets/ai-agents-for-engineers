# AGENTS.md — monitor

Polls RSS feeds, deduplicates, publishes `NewsItem` to RabbitMQ, exposes an HTTP API.
Runs as `uvicorn news_pipeline.monitor.app:app` (container `news-monitor`, port 8000).
Must not import anything from `news_pipeline.worker`.

## Stack (current implementation)

Python 3.12, uv, FastAPI + uvicorn, FastStream `RabbitBroker`, httpx, feedparser, aiosqlite,
prometheus-client. Style: ruff, line length 100. Uses the shared `news_pipeline/config.py`,
`schemas.py`, `transport.py` (changing them is a contract change for both services).

## Commands (run from the repo root)

```bash
uv sync --all-groups                                   # setup
uv run ruff format --check src/news_pipeline/monitor tests/test_monitor.py tests/test_feeds.py
uv run ruff check src/news_pipeline/monitor tests/test_monitor.py tests/test_feeds.py
uv run ruff format --check . && uv run ruff check .    # after touching shared modules
uv run pytest tests/test_feeds.py tests/test_monitor.py
# local run against the Compose broker:
RABBITMQ_HOST=127.0.0.1 DEDUP_DB_PATH=./seen.sqlite uv run uvicorn news_pipeline.monitor.app:app --port 8000
docker compose up --build -d monitor                   # rebuild + restart in Compose
docker compose logs monitor --tail 50
curl http://127.0.0.1:8000/health                      # {"status":"ok"}
curl -X POST http://127.0.0.1:8000/refresh             # {"new_items": N}
curl http://127.0.0.1:8000/metrics                     # Prometheus metrics
```

Definition of done: the ruff and pytest commands above pass. Changes to publish, confirm or
dedup behaviour also need a Compose round-trip (root `AGENTS.md` -> "Stack commands").

## External interface (keep it if the monitor is reimplemented)

- HTTP on port 8000: `GET /health` -> `{"status":"ok"}`, `POST /refresh` -> `{"new_items": N}`
  (single-flight with the schedule), `GET /metrics` (Prometheus text format).
- Publishes to `news.incoming` exactly per `docs/architecture/message-contract.md`.
- Marks an item seen only after the broker confirms; dedup state survives restarts.
- Reads env: `FEED_URLS`, `POLL_INTERVAL_SECONDS`, `HTTP_REQUEST_TIMEOUT_SECONDS`,
  `HTTP_USER_AGENT`, `DEDUP_DB_PATH`, `RABBITMQ_*`, `STARTUP_RETRY_*`, `LOG_LEVEL`.

## Modules

| File | Role |
|------|------|
| `app.py` | FastAPI app + `lifespan`: connects broker (with startup retry), declares queue, opens `SeenStore` and `httpx` client, starts `_scheduler_loop`. Endpoints `GET /health`, `GET /metrics`, `POST /refresh`. `run_poll(app, trigger)` holds `app.state.poll_lock` and records poll metrics. |
| `poller.py` | `poll_all_feeds`: fetch all feeds concurrently, filter by in-batch set + `SeenStore`, publish, mark seen for confirmed items, return confirmed count; records per-feed fetch/item metrics. |
| `feeds.py` | `fetch_feed` (httpx, raises `FeedFetchError`), `parse_feed` (feedparser -> `NewsItem`), `strip_html`, `normalize_whitespace`, `source_from_url` (`www.ria.ru` -> `ria_ru`), `iter_feed_urls`. |
| `dedup.py` | `SeenStore`: SQLite (aiosqlite) table `seen_links(source, link)` PK, file `DEDUP_DB_PATH` on volume `monitor_dedup`. |
| `publisher.py` | `declare_news_queue`, `publish_item` (`persist=True`, `message_id=sha256(link)`), `publish_items` (sequential, returns confirmed). |
| `metrics.py` | Prometheus registry + monitor metrics: feed fetch outcomes/duration, item stages, feed freshness, poll runs/duration. Exposed at `GET /metrics`. |

## Local invariants

- `mark_seen` only for items returned by `publish_items` (broker-confirmed). Never mark before publish.
- Polls are single-flight via one `asyncio.Lock`; `/refresh` waits, it does not skip or reset the schedule.
- The scheduler loop must survive any exception from a poll (log and keep going).
- Each feed is isolated: `_load_feed` catches everything and returns `[]`.
- Malformed entries (no link or title) are skipped with a warning, not raised.
- Missing date -> poll time in UTC + warning. Dates are always timezone-aware UTC.
- Text falls back content -> summary -> description -> title. No full-article scraping.
- Single active replica assumed (local SQLite). Do not scale `monitor` without redesigning dedup.
- Metrics labels are bounded: `source` comes from `FEED_URLS`; never label by link or title.
  Instrumentation must not change poll isolation or control flow.

## Tests

- `tests/test_feeds.py` — parsing, HTML stripping, User-Agent, fetch errors (`httpx.MockTransport`).
- `tests/test_monitor.py` — poll/dedup/publish with `TestRabbitBroker`, real temp SQLite,
  failed publish not marked seen, persistent JSON, `/health`, `/metrics`, `/refresh`, concurrent
  refreshes, metric deltas for fetch/parse outcomes, item stages and publish failures.
- Fixtures with sample RSS: `tests/fixtures.py`.

How to run them: see "Commands" above.

## Before changing

- New/changed `NewsItem` fields -> `docs/architecture/message-contract.md`.
- Dedup key or storage -> `docs/architecture/data-model.md` and `docs/technical-debt/known-issues.md`.
- New settings go into `news_pipeline/config.py` and the README env table.
