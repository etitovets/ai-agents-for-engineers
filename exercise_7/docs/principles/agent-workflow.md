# Agent workflow

Status: draft. How a coding agent works in this repository. Applies to every task, from a
one-line fix up to a feature.

```mermaid
flowchart LR
    orient[Orient] --> plan[Plan]
    plan --> edit[Edit]
    edit --> verify[Verify]
    verify -->|"fails"| edit
    verify -->|"passes"| remember[Update memory and docs]
```

## 1. Orient

1. Read root `AGENTS.md`, then the nested `AGENTS.md` of every package you will touch
   (`src/news_pipeline/monitor/`, `src/news_pipeline/worker/`).
2. Read `memory/active-context.md` and `memory/progress.md` for the current state.
3. Read the docs linked from `AGENTS.md` that match the task (contract, data model, beliefs).
4. Check `docs/technical-debt/known-issues.md` — the issue may already be known and deliberately deferred.

## 2. Plan

- Small, local change (one module, no contract/schema/ack impact): a short plan in chat is enough.
- Multi-file change, new dependency, or anything touching the contract, schema, ack semantics or
  Compose topology: create `docs/execution-plans/NNN-<name>.md` (next free number) with version,
  status, steps as checkboxes, acceptance checks, risks and a progress log. Get user confirmation.
- Name the verification commands in the plan before editing.

## 3. Edit

- Small slices; keep each slice green (tests pass) before moving on.
- Match surrounding style: ruff rules in `pyproject.toml`, line length 100, type hints,
  module docstrings that state policy.
- Keep the service boundary: monitor and worker import only `config`, `schemas`, `transport`.
- New settings -> `config.py` + README env table. New dependency -> `pyproject.toml` + `uv lock`,
  in the right group (`worker` for spaCy-only things, `dev` for tooling).
- Add or adjust tests together with behaviour changes; prefer the existing fakes
  (`httpx.MockTransport`, `TestRabbitBroker`, `FakeNlp`, `FakePool`).

## 4. Verify

Always:

```bash
uv run ruff format --check .
uv run ruff check .
uv run pytest
```

Additionally, when the change touches broker, ack, DB or Compose:

```bash
TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5432/news uv run pytest tests/test_repository.py
docker compose up --build -d
curl http://127.0.0.1:8000/health && curl -X POST http://127.0.0.1:8000/refresh
docker compose logs worker --tail 50
```

Report what was actually run and observed. Never claim a check passed if it was not run;
say "not verified" and why.

## 5. Update memory and docs

- `memory/active-context.md` — what is in progress now, next step, open questions.
- `memory/progress.md` — what was finished (date, short description, verification result).
- `memory/decisions.md` — decisions made during the task, with the reason.
- Execution plan — tick the steps, bump the version, append to the progress log, set the status.
- `docs/architecture/*` — if flow, schema or contract changed.
- `docs/technical-debt/known-issues.md` — remove fixed items, add newly found out-of-scope ones.
- Root/nested `AGENTS.md` — only if the map, commands or invariants changed (keep root at 100 lines or fewer).

## Stop and ask the user

- Changing `NewsItem`, `message_id` derivation, queue name or durability.
- Changing `db/init.sql` or anything that needs `docker compose down -v`.
- Changing the ack/reject/requeue behaviour.
- Requirements are ambiguous, or a check fails and the cause is unclear after one honest attempt.

## Never (without an explicit request)

- Destructive git commands (`reset --hard`, `push --force`, `clean -fd`, history rewrites), commits or pushes.
- `docker compose down -v` or deleting volumes or `seen.sqlite`.
- Hardcoding secrets, credentials or hosts; committing `.env`.
- Disabling tests, lint rules or type checks to get green.
- Fixing unrelated issues in passing — record them in `known-issues.md` instead.
