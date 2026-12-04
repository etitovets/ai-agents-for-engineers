# 001 — Prometheus metrics for monitor and worker

| Field | Value |
|-------|-------|
| Version | 0.3 |
| Status | implemented and verified |
| Created | 2026-12-02 |
| Updated | 2026-12-04 |
| Owner | agent + user review |
| Related | `docs/technical-debt/known-issues.md` ("No metrics") |

## Goal

Make the pipeline observable without reading logs: see per-feed health, publish throughput,
worker outcomes (stored / duplicate / rejected / requeued) and latency of NER and DB writes.

## Non-goals

- No Prometheus/Grafana containers in this plan (an optional follow-up).
- No tracing, no alerting rules.
- No change to the message contract, DB schema or ack semantics.

## Design

- Library: `prometheus-client` (main dependency group, used by both services; locked at 0.26.0).
- Monitor: expose `GET /metrics` on the existing FastAPI app (port 8000).
- Worker: `prometheus_client.start_http_server(WORKER_METRICS_PORT)` in `on_startup`
  (setting, default `9100`); the port is published in `docker-compose.yml`.
- Metric definitions live in each service (`monitor/metrics.py`, `worker/metrics.py`); nothing
  is shared, to keep the service boundary.
- Each service owns a private `CollectorRegistry`. This keeps monitor and worker series separate
  when both modules are imported in one test process and avoids default-registry surprises.
- Counter names are declared without `_total`; the client exports `<name>_total`.

### Metrics

| Name | Type | Labels | Where |
|------|------|--------|-------|
| `monitor_feed_fetch_total` | Counter | `source`, `outcome` (`ok`/`fetch_error`/`parse_error`) | `poller._load_feed` |
| `monitor_feed_fetch_duration_seconds` | Histogram | `source` | `poller._load_feed` |
| `monitor_feed_items_total` | Counter | `source`, `stage` (`parsed`/`skipped`/`new`/`published`/`publish_failed`) | `poller.poll_all_feeds` |
| `monitor_last_feed_success_timestamp_seconds` | Gauge | `source` | `poller._load_feed` |
| `monitor_polls_total` | Counter | `trigger` (`schedule`/`refresh`), `outcome` (`ok`/`error`) | `app.run_poll` |
| `monitor_poll_duration_seconds` | Histogram | `trigger` | `app.run_poll` |
| `monitor_last_poll_timestamp_seconds` | Gauge | — | `app.run_poll` |
| `monitor_last_poll_new_items` | Gauge | — | `app.run_poll` |
| `worker_messages_total` | Counter | `outcome` (`stored`/`duplicate`/`invalid`/`ner_error`/`db_error`) | `app.process_news`, middleware |
| `worker_messages_in_flight` | Gauge | — | `process_news` |
| `worker_ner_duration_seconds` | Histogram | — | `process_news` around `ner.extract` |
| `worker_db_duration_seconds` | Histogram | — | `process_news` around repository call |
| `worker_entities_per_news` | Histogram | — | after successful insert |
| `worker_ner_model_total` | Counter | `model` | after extraction |
| `worker_ner_language_total` | Counter | `language` | after extraction |

Label values are bounded. Monitor `source` comes from `FEED_URLS`; worker `model` comes from the
configured model map and `language` from the detector. Never label by `link`, `title`,
`message_id` or the message `source` (the payload field is unbounded).

`worker_messages_total` counts **attempts**, not final messages: a poison DB message increments
`db_error` on every redelivery and may still be stored later.

### Deliberate exclusions

- FastStream's `RabbitPrometheusMiddleware` is not used. Its Rabbit publish provider reads
  `routing_key`, while the monitor publishes by `queue=`, and on the worker it records handler
  exceptions as `status="error"` before FastStream's watcher decides nack/reject. The domain
  counters above are more accurate for the ack matrix.
- No multiprocess mode: each container runs one process. One exporter per worker container.

## Steps

- [x] 1. Add `prometheus-client` to `pyproject.toml`, `uv lock`, add `WORKER_METRICS_PORT` to
      `config.py` and README.
- [x] 2. Monitor: `monitor/metrics.py`, instrument `poller.py` and `app.py`, add `/metrics` route.
- [x] 3. Monitor tests: fetch/parse outcomes, item stages, publish failures, poll trigger,
      `/metrics` endpoint.
- [x] 4. Worker: `worker/metrics.py`, instrument `process_news` and `reject_invalid_payload`,
      start/stop the exporter in `on_startup`/`on_shutdown`.
- [x] 5. Worker tests: each ack-matrix path increments the right `outcome`; exporter serves
      `/metrics`.
- [x] 6. Compose: publish worker metrics port; update `docs/architecture/overview.md`.
- [x] 7. Verify: ruff + pytest; Compose round-trip, `curl :8000/metrics` and
      `curl :9100/metrics`; invalid-payload and replay checks.
- [x] 8. Update `known-issues.md` (remove "No metrics"), `memory/`, this plan's status.

## Acceptance checks

- `uv run ruff format --check .`, `uv run ruff check .`, `uv run pytest` all pass.
- After `docker compose up --build -d` and one `POST /refresh`:
  `monitor_feed_fetch_total{outcome="ok"}` > 0 for every source,
  `worker_messages_total{outcome="stored"}` grows to match new `news` rows.
- Publishing an invalid message increments `worker_messages_total{outcome="invalid"}`.
- Replaying a stored article increments `outcome="duplicate"` and leaves the DB unchanged.
- Every healthy source has `monitor_last_feed_success_timestamp_seconds` within one poll interval
  of `time()`.

## Risks

- Prometheus multiprocess mode is not needed (single uvicorn and FastStream process); if workers
  are later run with multiple processes, the exporter design must change.
- Exception-to-outcome mapping must not change ack behaviour: instrument around, re-raise as-is.
- Exporter bind failure (port collision) is logged and ignored so ingestion still starts.
- A fixed host mapping `9100:9100` conflicts with `docker compose --scale worker=N`; remove the
  mapping or use service discovery when scaling.
- Metrics are unauthenticated; expose them only on trusted networks.

## Progress log

| Date | Version | Change |
|------|---------|--------|
| 2026-12-02 | 0.1 | Plan drafted |
| 2026-12-04 | 0.2 | Refined design (per-service registries, feed freshness/latency, language/model counters, exporter failure handling, test isolation); implemented monitor/worker metrics, tests and Compose port |
| 2026-12-04 | 0.3 | Compose round-trip passed: 720 items published/stored, both `/metrics` endpoints live, invalid and replay outcomes verified; stack brought down without deleting volumes. A temporary `.env` was needed because TD-11 is still open |
