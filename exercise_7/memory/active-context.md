# Active context

- **Now:** Prometheus metrics for monitor + worker are implemented and verified
  (`docs/execution-plans/001-metrics.md` v0.3). Ruff, pytest and the Compose round-trip passed.
- **Next step:** nothing blocking. Optional follow-ups: Prometheus/Grafana stack, alert rules,
  or TD-11 (missing `.env.example`).
- **Open questions:** none. Worker host port `9100:9100` conflicts with
  `docker compose --scale worker=N`; documented, drop the mapping if scaling.
- **Constraints:** no contract/schema/ack changes. Metrics labels stay bounded (no link/title/
  message source). Exporter failure must not stop ingestion.
