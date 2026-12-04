# Message contract: `news.incoming`

Status: draft. Contract version: **v1 (implicit — no version field on the wire)**.
Source of truth: `src/news_pipeline/schemas.py` (`NewsItem`), `src/news_pipeline/transport.py`,
`src/news_pipeline/monitor/publisher.py`.

## Transport

| Property | Value |
|----------|-------|
| Broker | RabbitMQ, default exchange, routing key = queue name |
| Queue | `RABBITMQ_QUEUE` (default `news.incoming`), `durable=True` |
| Body | `NewsItem` serialized as JSON by FastStream |
| Content type | `application/json` |
| Delivery mode | persistent (`persist=True`) |
| `message_id` | `sha256(str(link))` hex — identical for every redelivery of one article |
| Publisher | monitor, with publisher confirms (`publish` returns only after broker accepts) |
| Consumer | worker `handle_news`, `retry=WORKER_MAX_RETRIES` |

## Payload fields

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `source` | `str` | yes | Feed host with dots replaced, e.g. `ria_ru`, `tass_ru`, `kommersant_ru` |
| `title` | `str` | yes | HTML stripped, whitespace collapsed |
| `link` | `HttpUrl` | yes | Article URL, query string kept; idempotency key downstream |
| `published_at` | `datetime` | yes | ISO 8601, timezone-aware UTC; poll time if the feed had none |
| `text` | `str` | yes | content/summary/description, HTML stripped; falls back to title |
| `guid` | `str \| null` | no | Feed entry id, diagnostics only |

Example:

```json
{
  "source": "ria_ru",
  "title": "Путин провёл переговоры в Москве",
  "link": "https://ria.ru/20240115/article.html",
  "published_at": "2024-01-15T12:00:00Z",
  "text": "Владимир Путин встретился с главой Газпрома в Москве.",
  "guid": null
}
```

## Validation on the consumer

- FastStream parses the body into `NewsItem` (pydantic).
- `ValidationError` -> middleware `reject_invalid_payload` -> `RejectMessage` (no requeue, dropped, logged).
- Unknown extra fields are ignored by pydantic's default config (forward-compatible).

## Compatibility rules

Monitor and worker are deployed independently, and old messages may sit in the durable queue.

1. **Allowed without coordination:** adding an optional field with a default.
   Deploy the worker first, then the monitor.
2. **Breaking (needs a plan in `docs/execution-plans/`):** removing or renaming a field, making an
   optional field required, changing a type or meaning, changing `message_id` derivation,
   changing queue name or durability.
3. For a breaking change: introduce an explicit `schema_version` field (or a new queue
   `news.incoming.v2`), run old and new consumers side by side until the old queue drains.
4. `message_id` must stay deterministic per article — the worker retry counter depends on it.
5. Any change here updates `schemas.py`, this document, and the tests in `tests/test_worker.py`
   and `tests/test_monitor.py` together.

## Open points

- No explicit version field (tracked in `docs/technical-debt/known-issues.md`).
- No DLQ for rejected messages.
