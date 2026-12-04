# 001 — Prometheus metrics for monitor and worker

| Field | Value |
|-------|-------|
| Version | 0.1 (draft) |
| Status | proposed — not started |
| Created | 2026-12-02 |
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

- Library: `prometheus-client` (main dependency group, used by both services).
- Monitor: expose `GET /metrics` on the existing FastAPI app (port 8000).
- Worker: `prometheus_client.start_http_server(WORKER_METRICS_PORT)` in `on_startup`
  (new setting, default `9100`); expose the port in `docker-compose.yml`.
- Metric definitions live in each service (`monitor/metrics.py`, `worker/metrics.py`); nothing
  shared, to keep the service boundary.

### Metrics

| Name | Type | Labels | Where |
|------|------|--------|-------|
| `monitor_feed_fetch_total` | Counter | `source`, `outcome` (`ok`/`fetch_error`/`parse_error`) | `poller._load_feed` |
| `monitor_feed_items_total` | Counter | `source`, `stage` (`parsed`/`new`/`published`/`publish_failed`) | `poller.poll_all_feeds` |
| `monitor_poll_duration_seconds` | Histogram | `trigger` (`schedule`/`refresh`) | `app.run_poll` |
| `monitor_last_poll_timestamp_seconds` | Gauge | — | `app.run_poll` |
| `worker_messages_total` | Counter | `outcome` (`stored`/`duplicate`/`invalid`/`ner_error`/`db_error`) | `app.process_news`, middleware |
| `worker_ner_duration_seconds` | Histogram | — | `process_news` around `ner.extract` |
| `worker_db_duration_seconds` | Histogram | — | `process_news` around repository call |
| `worker_entities_per_news` | Histogram | — | after successful insert |

Label values are bounded (source names come from `FEED_URLS`); never use `link` as a label.

## Steps

- [ ] 1. Add `prometheus-client` to `pyproject.toml`, `uv lock`, add `WORKER_METRICS_PORT` to `config.py` and README.
- [ ] 2. Monitor: `monitor/metrics.py`, instrument `poller.py` and `app.py`, add `/metrics` route.
- [ ] 3. Monitor tests: counters change after a poll with a failing feed and a failed publish (`tests/test_monitor.py`).
- [ ] 4. Worker: `worker/metrics.py`, instrument `process_news` and `reject_invalid_payload`, start exporter in `on_startup`.
- [ ] 5. Worker tests: each ack-matrix path increments the right `outcome` (`tests/test_worker.py`).
- [ ] 6. Compose: expose worker metrics port; update `docs/architecture/overview.md`.
- [ ] 7. Verify: ruff + pytest; Compose round-trip, `curl :8000/metrics` and `curl :9100/metrics`.
- [ ] 8. Update `known-issues.md` (remove "No metrics"), `memory/`, this plan's status.

## Acceptance checks

- `uv run ruff format --check .`, `uv run ruff check .`, `uv run pytest` all pass.
- After `docker compose up --build -d` and one `POST /refresh`:
  `monitor_feed_fetch_total{outcome="ok"}` > 0 for every source,
  `worker_messages_total{outcome="stored"}` grows to match new `news` rows.
- Publishing an invalid message increments `worker_messages_total{outcome="invalid"}`.
- Replaying a stored article increments `outcome="duplicate"` and leaves the DB unchanged.

## Risks

- Prometheus multiprocess mode is not needed (single uvicorn and FastStream process); if workers
  are later run with multiple processes, the exporter design must change.
- Exception-to-outcome mapping must not change ack behaviour: instrument around, re-raise as-is.
- Worker port collision on the host; keep it configurable.

## Progress log

| Date | Version | Change |
|------|---------|--------|
| 2026-12-02 | 0.1 | Plan drafted |
