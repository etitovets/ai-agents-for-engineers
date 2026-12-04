# Data model

Status: draft. Source of truth: `db/init.sql`, `src/news_pipeline/worker/repository.py`,
`src/news_pipeline/monitor/dedup.py`.

## PostgreSQL

```mermaid
erDiagram
    news ||--o{ entities : has
    news {
        BIGSERIAL id PK
        TEXT source
        TEXT title
        TEXT link UK
        TIMESTAMPTZ published_at
        TEXT text
        TIMESTAMPTZ created_at
    }
    entities {
        BIGSERIAL id PK
        BIGINT news_id FK
        TEXT text
        TEXT label
        INTEGER count
    }
```

### `news`

| Column | Type | Notes |
|--------|------|-------|
| `id` | `BIGSERIAL PK` | |
| `source` | `TEXT NOT NULL` | Feed host, e.g. `ria_ru` |
| `title` | `TEXT NOT NULL` | HTML stripped; any language |
| `link` | `TEXT UNIQUE NOT NULL` | **Idempotency key** (`str(NewsItem.link)`) |
| `published_at` | `TIMESTAMPTZ` | UTC; poll time if the feed had no date |
| `text` | `TEXT NOT NULL` | Feed summary/content, falls back to title |
| `created_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` | Insert time |

### `entities`

| Column | Type | Notes |
|--------|------|-------|
| `id` | `BIGSERIAL PK` | |
| `news_id` | `BIGINT NOT NULL` FK -> `news.id ON DELETE CASCADE` | |
| `text` | `TEXT NOT NULL` | Whitespace-normalized entity text |
| `label` | `TEXT NOT NULL` | Normalized label: `PER`, `ORG`, `LOC`, `MISC` (mapped from the model used) |
| `count` | `INTEGER NOT NULL CHECK (count > 0)` | Occurrences in this article |

`UNIQUE (news_id, text, label)`: one row per distinct entity per article.

The article language and the NER model used are **not stored** (logged only). Rows written
before multilingual support came from `ru_core_news_sm`, whose labels are already
`PER`/`ORG`/`LOC`, so old and new rows share one label set.

### Indexes

- `news.link` unique constraint index (implicit) and `idx_news_link` (redundant, see known issues).
- `idx_news_created_at` on `news(created_at DESC)` — recent-news queries.
- `idx_entities_news_id` on `entities(news_id)` — overlaps the leading column of the unique index.

## Deduplication layers

| Layer | Where | Key | When written | Purpose |
|-------|-------|-----|--------------|---------|
| In-batch | `poller.py` (memory) | `link` | During one poll per feed | Same link twice in one feed |
| Monitor | SQLite `seen_links` | `(source, link)` PK | After broker confirm | Avoid republishing across polls/restarts |
| Storage | Postgres `news` | `link` UNIQUE | In worker transaction | Final idempotency, absorbs all redeliveries |

The storage layer is authoritative. The monitor layer is an optimization; losing `seen.sqlite`
only causes a burst of duplicate messages that the worker ignores.

Note the key mismatch: the same link from two sources is published twice but stored once,
under whichever source arrived first.

## Write path (worker)

```
BEGIN
  INSERT INTO news ... ON CONFLICT (link) DO NOTHING RETURNING id
  -- no row -> replay: return False, entities untouched
  INSERT INTO entities ... ON CONFLICT (news_id, text, label) DO NOTHING   -- executemany
COMMIT
```

A failure anywhere rolls back the news row together with its entities, so a requeued message
can be retried cleanly.

## Schema changes

No migration tool. `db/init.sql` runs only when `postgres_data` is empty. To change the schema:
edit `db/init.sql`, then either recreate the volume (`docker compose down -v`, destroys data —
ask first) or apply the equivalent SQL manually. Update this file in the same change.
