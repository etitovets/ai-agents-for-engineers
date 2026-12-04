# Decisions

## 2026-12-04 — Prometheus metrics

- **Private `CollectorRegistry` per service** instead of the default registry: keeps monitor and
  worker series isolated when both modules are imported in one test process and avoids
  duplicate-registration surprises. Process/GC collectors are omitted; domain metrics only.
- **Metric definitions stay in each service** (`monitor/metrics.py`, `worker/metrics.py`): the
  monitor/worker boundary allows sharing only `config`, `schemas`, `transport`.
- **No FastStream `RabbitPrometheusMiddleware`:** its Rabbit publish provider reads
  `routing_key` while the monitor publishes by `queue=`, and on consume it records exceptions
  before FastStream's watcher decides nack/reject. The domain counters are more accurate.
- **Counters count attempts, not final messages:** a DB error increments `db_error` on every
  redelivery and may later increment `stored`. Documented in metric help and README.
- **Worker `source` is not a metric label** because it comes from the queue payload and is
  unbounded; monitor `source` is safe because it comes from `FEED_URLS`.
- **Exporter bind failure is non-fatal** (logged, ingestion continues). Fixed host port
  `9100:9100` is local-dev friendly but breaks `--scale worker`; documented.
- **Endpoints only:** no Prometheus/Grafana containers in this change.
- **Compose verification used a temporary local `.env`** (defaults only) because `.env.example`
  is still missing (TD-11); the file was removed after the run and is not part of the change.
