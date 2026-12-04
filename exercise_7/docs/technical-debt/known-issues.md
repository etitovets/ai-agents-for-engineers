# Known issues (deliberately not fixed now)

Status: draft. Each item: impact, why deferred, what a fix would look like. When you fix one,
delete it here and record the change in `memory/progress.md`. When you find a new one that is out
of scope for your task, add it here instead of fixing it in passing.

| ID | Area | Severity |
|----|------|----------|
| TD-01 | worker / broker | medium |
| TD-02 | worker | low |
| TD-03 | monitor | medium |
| TD-04 | monitor / data | low |
| TD-05 | contract | medium |
| TD-06 | db | medium |
| TD-07 | db | low |
| TD-08 | monitor | low |
| TD-09 | monitor | low |
| TD-10 | worker | low |
| TD-11 | docs / repo | low |
| TD-12 | observability | medium |
| TD-13 | worker / data | low |
| TD-14 | worker / NER quality | medium |
| TD-15 | worker / NER quality | low |

## TD-01 No dead-letter queue
- **Impact:** rejected messages (invalid payload, NER error, retries exhausted) are logged and lost.
- **Deferred because:** volumes are small; the article will usually reappear only if `seen.sqlite`
  is lost. Needs broker topology change.
- **Fix:** DLX + `news.incoming.dlq`, declared in `transport.py`; a requeue tool.

## TD-02 Retry counter is per process and in memory
- **Impact:** a worker restart resets the count; with several workers a poison message can be
  retried `N x workers` times.
- **Deferred because:** DB errors are rare; bounded enough in practice.
- **Fix:** quorum queue with `x-delivery-limit`, or the redelivery count in a header.

## TD-03 SQLite dedup allows only one monitor replica
- **Impact:** scaling `monitor` would publish duplicates (absorbed by the worker, but wasteful)
  and race on `/refresh`.
- **Deferred because:** a single monitor is enough for 3 feeds.
- **Fix:** move seen-state to Postgres or Redis, plus a leader election or a distributed lock for polls.

## TD-04 Dedup key differs between layers
- **Impact:** monitor keys on `(source, link)`, Postgres on `link`. The same URL in two feeds is
  published twice and stored once under the first source; the second source is lost.
- **Deferred because:** cross-feed URL overlap has not been observed.
- **Fix:** decide on one key; if multi-source matters, add a `news_sources` table.

## TD-05 No contract version field
- **Impact:** breaking changes to `NewsItem` cannot be detected by consumers; old messages in the
  durable queue may fail validation and be dropped.
- **Deferred because:** a single producer and consumer are deployed together today.
- **Fix:** add `schema_version` (see `docs/architecture/message-contract.md`).

## TD-06 No DB migrations
- **Impact:** `db/init.sql` runs only on an empty volume; schema changes need `down -v` (data loss)
  or manual SQL.
- **Deferred because:** the schema has been stable; the data is re-fetchable from feeds only partially.
- **Fix:** Alembic or numbered SQL migrations applied at worker startup.

## TD-07 Redundant indexes
- **Impact:** `idx_news_link` duplicates the index behind `UNIQUE (link)`; `idx_entities_news_id`
  overlaps the leading column of `UNIQUE (news_id, text, label)`. Extra write cost and disk usage.
- **Deferred because:** negligible at current size; dropping them is a schema change (TD-06).
- **Fix:** remove both from `db/init.sql` with the first migration.

## TD-08 `/health` is liveness only
- **Impact:** returns `ok` even if the broker connection or the SQLite store is broken.
- **Fix:** add `/ready` checking broker connectivity and the store; wire it into a Compose healthcheck.

## TD-09 Sequential publishing
- **Impact:** a cold start (~700 items) publishes one confirm at a time; slow on a remote broker.
- **Deferred because:** acceptable latency locally.
- **Fix:** bounded concurrent publishes (`asyncio.gather` with a semaphore), keeping mark-after-confirm.

## TD-10 Duplicate log lines for replays
- **Impact:** both `repository.py` and `worker/app.py` log the duplicate skip at INFO; noisy logs.
- **Fix:** keep the log in `process_news` only (or lower the repository log to DEBUG).

## TD-11 README references missing files
- **Impact:** `README.md` mentions `.env.example`, `.python-version` and `Dockerfile.*.bak`, which are
  not in the repo. `docker-compose.yml` requires `.env` (`env_file`), so the quickstart
  `cp .env.example .env` fails.
- **Fix:** add `.env.example` and `.python-version`, drop the `.bak` mention.

## TD-12 No metrics
- **Impact:** throughput, per-feed failures and the reject rate are visible only in logs.
- **Plan:** `docs/execution-plans/001-metrics.md`.

## TD-13 Article language and NER model are not stored
- **Impact:** you cannot query news by language or tell which model produced the entities;
  the language is only in the worker logs (`Stored ... language=.. model=..`).
- **Deferred because:** it needs a schema change (`news.language`, `news.ner_model`) and TD-06.
- **Fix:** add the columns with the first migration; optionally also take the feed's `<language>`
  tag in the monitor as a hint (that is a contract change).

## TD-14 Fallback model quality
- **Impact:** languages without their own model (de, fr, uk, ...) go to `xx_ent_wiki_sm`, which
  has lower recall and precision than dedicated models and only emits PER/ORG/LOC/MISC.
- **Deferred because:** default feeds are ru + en; other languages still get entities.
- **Fix:** add dedicated models for languages that show up in real feeds (steps in the worker `AGENTS.md`).

## TD-15 Short texts can be misdetected
- **Impact:** very short, name-heavy text (headline only, no summary) may be detected as the
  wrong language with high confidence (observed: an English two-liner detected as `nl`, 0.92).
  The article then goes to the fallback model, so entities are still extracted, but with lower quality.
- **Deferred because:** real feed items usually have a summary; the failure mode degrades gracefully.
- **Fix options:** use the feed `<language>` as a prior, restrict candidates via
  `LanguageIdentifier.set_languages`, or raise `LANG_DETECT_MIN_PROB` for short inputs.
