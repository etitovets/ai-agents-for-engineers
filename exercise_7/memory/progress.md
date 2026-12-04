# Progress

## 2026-12-04 — Prometheus metrics (plan 001 v0.2)

- Added `prometheus-client` 0.26.0 to the main dependency group and locked it.
- Monitor: `monitor/metrics.py` (private registry), feed fetch outcomes/duration, item stages,
  per-feed freshness, poll runs/duration, `GET /metrics` on port 8000.
- Worker: `worker/metrics.py` (private registry), per-attempt outcomes, in-flight gauge,
  NER/DB duration, entities, language/model counters, exporter on `WORKER_METRICS_PORT=9100`
  with non-fatal bind failure and clean shutdown.
- Compose publishes `9100:9100`; `Dockerfile.worker` exposes 9100.
- Tests: monitor metric deltas + `/metrics`; worker deltas for every ack path + exporter endpoint.
- Docs: plan 001 updated to v0.2, architecture overview, README metrics section, nested
  `AGENTS.md`, root commands, TD-12 removed.

Verification so far:

- `uv run ruff format .` -> 23 files unchanged after formatting.
- `uv run ruff check .` -> All checks passed.
- `uv run pytest -q` -> 64 passed, 2 skipped (DB tests need `TEST_DATABASE_URL`).
- Compose round-trip -> passed: 720 items published and stored (720 news / 2831 entities);
  both `/metrics` endpoints live; `stored` = 720; invalid 0 -> 1; replay duplicate 0 -> 1 with DB
  counts unchanged. Stack brought down with `docker compose down` (volumes preserved). A temporary
  `.env` was created (TD-11 still open) and removed after verification.
