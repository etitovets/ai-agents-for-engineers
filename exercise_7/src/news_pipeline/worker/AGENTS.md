# AGENTS.md — worker

Consumes `NewsItem` from RabbitMQ `news.incoming`, runs spaCy NER, persists to PostgreSQL.
**Input is language-agnostic: any language is accepted; the NER model is chosen per article**
(see "Multilingual NER" below). Do not assume Russian or any other single language.
Runs as `faststream run news_pipeline.worker.app:app` (container `news-worker`).
Must not import anything from `news_pipeline.monitor`.

## Modules

| File | Role |
|------|------|
| `app.py` | `RabbitBroker` + `FastStream` app. `on_startup`: start the metrics exporter, build `NERProcessor` from settings and `load()` it in a thread, create asyncpg pool with retry, build `NewsRepository`. Middleware `reject_invalid_payload`. Subscriber `handle_news` -> `process_news` (logs `language` and `model`). |
| `ner.py` | `make_langid_detector` (`py3langid`), `NERProcessor.detect` (errors -> `"und"`), `NERProcessor.choose_model` (lang -> model, else fallback), `normalize_label` (`LABEL_MAP`), `extract_sync` -> `NerResult(language, model, entities)`; `extract` wraps it in `asyncio.to_thread`. |
| `repository.py` | `NewsRepository.insert_news_and_entities`: one transaction, `INSERT ... ON CONFLICT (link) DO NOTHING RETURNING id`, then `executemany` into `entities`. Returns `False` on replay. |
| `metrics.py` | Prometheus registry + worker metrics (outcomes, in-flight, NER/DB duration, entities, language/model) and the HTTP exporter on `WORKER_METRICS_PORT` (9100). |

## Multilingual NER

`title + "\n" + text`, truncated to `NER_MAX_CHARS`, is language-detected, then routed:

| Detected language | Model |
|-------------------|-------|
| `ru` (prob >= `LANG_DETECT_MIN_PROB`) | `ru_core_news_sm` |
| `en` (prob >= `LANG_DETECT_MIN_PROB`) | `en_core_web_sm` |
| any other, low confidence, or detector error | `xx_ent_wiki_sm` (fallback, multilingual) |

Settings: `NER_MODELS` (`ru=ru_core_news_sm,en=en_core_web_sm`), `NER_FALLBACK_MODEL`
(`xx_ent_wiki_sm`), `LANG_DETECT_MIN_PROB` (`0.5`). Parsed by `Settings.ner_model_map`.

Labels are normalized to **PER, ORG, LOC, MISC** before storage:
`PER`/`PERSON` -> PER; `LOC`/`GPE`/`FAC` -> LOC; `ORG` -> ORG; `MISC`/`NORP`/`EVENT`/`PRODUCT`/
`WORK_OF_ART`/`LAW`/`LANGUAGE` -> MISC; unknown labels -> MISC; `DATE`/`TIME`/`MONEY`/`PERCENT`/
`QUANTITY`/`ORDINAL`/`CARDINAL` are dropped.

Rules:
- Never hardcode a language or model name in code; everything goes through settings.
- Unknown language or a detection failure -> fallback model, **never** a reject.
- All configured models + the detector are loaded once in `load()` at startup.
- Code after `ner.py` sees only canonical labels; the detected language is logged, not stored
  (storing it is a schema change — ask first).
- Very short, name-heavy texts can be misdetected (they then go to the fallback). Known issue.

How to add a language (e.g. German, `de_core_news_sm`):
1. Add the model wheel URL to the `worker` group and `[tool.uv.sources]` in `pyproject.toml`, `uv lock`.
2. Add `de=de_core_news_sm` to the `NER_MODELS` default in `config.py` and the README env table.
3. Add the model to the build-time `spacy.load` check in `Dockerfile.worker`.
4. Extend `LABEL_MAP` if the model emits new labels.
5. Add a routing case and a real-model case to `tests/test_worker.py`.

## Ack matrix (FastStream subscriber, `retry=WORKER_MAX_RETRIES`)

| Outcome | Action |
|---------|--------|
| Stored, or duplicate link (replay) | ack after commit |
| `ValidationError` (bad payload) | reject via middleware, no requeue |
| NER exception (model crash) | `RejectMessage`, nothing written |
| DB / unexpected error | re-raise -> nack + requeue, up to N times per process, then reject |

No DLQ: rejected messages are logged and dropped. The retry counter is in memory and keyed by
`message_id` (`sha256(link)`, set by the monitor).

`worker_messages_total{outcome}` counts **attempts**, not final messages: a transient DB error
increments `db_error` on every redelivery. Instrumentation wraps the existing paths and must not
change ack/reject/requeue behaviour. Labels are bounded (`outcome`, configured `model`, detector
`language`); never label by link, title or the message `source`.

## Rules

- Keep news row + entities in the same transaction; never write entities for a replayed link.
- Never load a spaCy model per message; never run inference on the event loop.
- Invalid-payload handling must stay a subscriber middleware (decoders run outside the ack scope).
- Schema changes: edit `db/init.sql`, update `docs/architecture/data-model.md`; existing volumes
  need `docker compose down -v` or manual SQL (ask the user first). No migration tool.

## Tests

- `tests/test_worker.py`:
  - offline, with a fake detector and one `FakeNlp` per model: routing (ru, en, unknown -> fallback,
    low confidence -> fallback), detector error -> fallback, label normalization, aggregation,
    whitespace, truncation, empty input;
  - real models (`importorskip`): ru, en and de -> `xx_ent_wiki_sm`;
  - `process_news` ack paths and the subscriber via `TestRabbitBroker`;
  - metric deltas for stored / duplicate / ner_error / db_error / invalid and the exporter endpoint.
- `tests/test_repository.py` — `FakePool` unit tests; real Postgres tests run only with
  `TEST_DATABASE_URL` (replay idempotency, rollback on entity failure).

Run: `uv run pytest tests/test_worker.py tests/test_repository.py`.
