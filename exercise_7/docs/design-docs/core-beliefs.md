# Core beliefs

Status: draft. These principles explain existing decisions and decide new ones. If a change
conflicts with one of them, raise it with the user before implementing.

## 1. At-least-once + idempotent storage, not exactly-once

Exactly-once across RSS, RabbitMQ and Postgres would need distributed transactions. We accept
duplicate messages and make every write idempotent instead (`ON CONFLICT (link) DO NOTHING`,
mark-seen only after confirm).
*Consequence:* every new consumer side effect must be safe to replay.

## 2. Correctness lives in database constraints, not process state

`news.link UNIQUE`, `UNIQUE (news_id, text, label)`, FK cascade and `CHECK (count > 0)` keep
data consistent no matter how many workers run or restart. In-memory state (retry counter,
in-batch set, lock) is only an optimization.
*Consequence:* prefer a constraint plus a single transaction over application-level checks.

## 3. Services share only the contract

Monitor and worker never import each other; they share `schemas.py`, `transport.py`, `config.py`.
They build into separate images with separate dependency groups (spaCy only in the worker).
*Consequence:* contract changes are explicit, reviewed and versioned
(`docs/architecture/message-contract.md`).

## 4. Isolate failures: one feed, one message

A broken feed must not stop other feeds; a broken message must not block the queue.
Deterministic failures (invalid payload, NER error) are rejected immediately; transient ones
(DB) are retried a bounded number of times.
*Consequence:* new failure modes must be classified as deterministic or transient.

## 5. Offline tests by default, real infrastructure before "done"

Unit tests use `httpx.MockTransport`, `TestRabbitBroker`, fake NLP and temp SQLite — fast and
deterministic. But the decoder/ack-scope bug was found only by a real Compose run.
*Consequence:* changes to broker, ack or DB behaviour also need a Compose round-trip.

## 6. Configuration only from the environment

All settings are in `Settings` (`config.py`) with safe defaults and env overrides; no secrets
or hosts hardcoded elsewhere.
*Consequence:* a new knob means a new `Settings` field plus a README env table row.

## 7. Language-agnostic input, per-language models

The pipeline collects news in any language. Nothing upstream of NER may assume a language.
The worker detects the language per article and uses the best available spaCy model, with a
multilingual fallback, so an unsupported language degrades quality but never loses a message.
Labels are normalized to one set (PER/ORG/LOC/MISC), so storage and queries do not depend on
which model ran.
*Consequence:* adding a language is configuration plus a model dependency, not new code paths;
see "Multilingual NER" in `src/news_pipeline/worker/AGENTS.md`.
