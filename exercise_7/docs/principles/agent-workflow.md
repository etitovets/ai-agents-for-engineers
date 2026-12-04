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
- Match the stack and style of the service you are in, as described in its `AGENTS.md`
  ("Stack" section). Services may be implemented in different languages.
- Keep the service boundary: services share only the message contract and env settings
  (in the current Python implementation: `config`, `schemas`, `transport`).
- New settings -> the shared settings implementation + README env table. New dependency -> the
  service's own dependency manifest (see its `AGENTS.md`).
- Add or adjust tests together with behaviour changes; prefer the existing test doubles listed in
  the service's `AGENTS.md` ("Tests").

## 4. Verify

Always: the checks in the "Commands" section of every service you touched
(`src/news_pipeline/monitor/AGENTS.md`, `src/news_pipeline/worker/AGENTS.md`). A change to the
shared contract or settings means running both services' checks.

Additionally, when the change touches broker, ack, DB or Compose: the service's DB/integration
checks and a Compose round-trip with the "Stack commands" from the root `AGENTS.md`
(`docker compose up --build -d`, service smoke checks, `docker compose logs <service>`, psql and
queue status).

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
