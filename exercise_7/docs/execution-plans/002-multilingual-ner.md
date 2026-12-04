# 002 — Multilingual NER (language detection in the worker)

| Field | Value |
|-------|-------|
| Version | 1.0 |
| Status | implemented; Compose round-trip pending (see progress log) |
| Created | 2026-12-04 |
| Owner | agent + user review |
| Related | `src/news_pipeline/worker/AGENTS.md` ("Multilingual NER"), core belief 7 |

## Goal

Collect and process news in any language. Previously the worker ran only `ru_core_news_sm`,
so non-Russian articles got poor or no entities.

## Decisions (agreed with the user)

- Language is detected **in the worker** from `title + text`, so the message contract stays as it is.
- Per-language models are used where available (`ru`, `en`), with the multilingual
  `xx_ent_wiki_sm` as the fallback for everything else.
- Labels are normalized to PER/ORG/LOC/MISC; numeric and temporal labels are dropped.
- Out of scope: the DB schema (the language is not stored, see TD-13), the contract, and the ack semantics.

## Steps

- [x] 1. Dependencies: `en_core_web_sm` 3.7.1, `xx_ent_wiki_sm` 3.7.0, `py3langid` 0.2.x
      (0.3 requires numpy>=2, which conflicts with spaCy 3.7). `uv lock`.
- [x] 2. Settings: `NER_MODELS`, `NER_FALLBACK_MODEL`, `LANG_DETECT_MIN_PROB` replace `NER_MODEL`;
      BBC World added to the default `FEED_URLS`.
- [x] 3. `ner.py`: detector, `choose_model`, `LABEL_MAP`/`normalize_label`, `NerResult`.
- [x] 4. `worker/app.py`: build from settings, log language/model. `Dockerfile.worker` loads all models.
- [x] 5. Tests: routing, fallback, detector error, label map, real ru/en/de models, English feed fixture.
- [x] 6. Docs: root and worker `AGENTS.md`, README, architecture, core beliefs, known issues (TD-13..15).
- [ ] 7. Compose round-trip (`docker compose up --build -d`, `/refresh`, SQL label check).

## Acceptance checks

- `uv run ruff format --check .`, `uv run ruff check .`, `uv run pytest` pass.
- Worker log shows all three models loaded once at startup.
- "Stored" log lines show both `language=ru` and `language=en`.
- `SELECT n.source, e.label, count(*) FROM news n JOIN entities e ON e.news_id = n.id GROUP BY 1, 2;`
  returns only PER/ORG/LOC/MISC for every source, including `feeds_bbci_co_uk`.

## Risks

- Worker image is about 25 MB larger and loads 3 models at startup (more RAM, slower start).
- Short texts can be misdetected (TD-15); they degrade to the fallback model.
- Environments that set `NER_MODEL` must switch to `NER_MODELS` / `NER_FALLBACK_MODEL`.

## Progress log

| Date | Version | Change |
|------|---------|--------|
| 2026-12-04 | 0.1 | Plan agreed (worker-side detection, per-language models + xx fallback) |
| 2026-12-04 | 1.0 | Steps 1-6 done; ruff + pytest green (53 passed, 2 DB tests skipped) |
