# Trial records in PostgreSQL

Schema: `backend/app/migrations/versions`. Application access: `backend/app/store.py`. Covers FR-04, FR-08 to FR-10, FR-18, FR-19 and AC-24, as far as storage goes.

## Entities

```mermaid
erDiagram
    REVIEWERS ||--o{ TRIALS : owns
    SNAPSHOTS ||--o{ TRIALS : "fixes the content of"
    TRIALS ||--|{ ROLE_EXECUTIONS : "has seven"
    ROLE_EXECUTIONS ||--o{ MODEL_CALLS : "is attempted by"
    MODEL_CALLS |o--o| ROLE_EXECUTIONS : "is accepted by"
    TRIALS ||--o| HUMAN_JUDGMENTS : "may have"
```

| Table | Holds |
|---|---|
| `reviewers` | A persistent identity with a private label and role. It doesn't depend on sessions. Access codes arrive in Turn 7. |
| `snapshots` | The exact case, profiles, prompts, schemas and settings, stored once per SHA-256 hash. |
| `trials` | Owner, snapshot, version, model configuration, status, timestamps, publication time, and whether the models were synthetic. |
| `role_executions` | One row for each of the seven roles: assigned model, status and accepted output. |
| `model_calls` | One row per attempt: requested and returned model, original reply, issues, tokens, latency, and actual, estimated and reserved cost. |
| `human_judgments` | The reviewer's own optional verdict, apart from every AI result. No feature uses it yet. |

Sample results are never stored here.

## Allowed state changes

- **Trial:** `queued` → `running_advocates` → `running_judges` → `completed` or `completed_recovered`. Any unfinished state can become `failed`. A finished trial never restarts.
- **Role:** `pending` → `running` → `succeeded`, `failed` or `uncertain`. `failed` can run again or become `recovered`. `uncertain` must first be resolved as succeeded or failed.
- **Attempt:** `pending` → `succeeded`, `failed` or `uncertain`; `uncertain` → `succeeded` or `failed`.

## What PostgreSQL enforces by itself

Constraints and triggers apply these rules, so a bug in the application can't break them.

- One unfinished trial per reviewer, even when several starts arrive together.
- Judges start only with four saved arguments; a trial completes only with seven saved results.
- A trial can't be marked failed while a role is still running.
- Snapshots, trial setup, accepted outputs and finished attempts can't be changed. Trials, roles, attempts and snapshots can't be deleted.
- Every role and attempt uses the model assigned at the start.
- One unresolved attempt and one successful attempt per role at most.
- A human judgment belongs to the owner of its trial. Only completed trials can be published.

The database's owner account can still disable triggers. A hosted database should give the application a more limited account; that is not set up yet.

## Saving a model call safely

1. `begin_attempt` commits a `pending` row before anything is sent.
2. The call is made.
3. `record_success`, `record_failure` or `record_uncertain` saves the attempt and its role together.

If step 3 fails, repeat step 3 with the same attempt ID. An identical save changes nothing, and a contradictory one is refused. Never repeat step 2 to recover a result.

| What goes wrong | What happens now | Still to do |
|---|---|---|
| Saving a result fails | Nothing is half-saved; the same save can be repeated | Automatic, limited retries (Turn 6) |
| It is unclear whether a save was committed | Repeating it is safe | Same |
| The app stops during a call | The attempt stays `pending` and blocks a repeat, because the call may have been billed | Marking it `uncertain` at startup (Turn 6) |
| The app stops with an unsaved reply | The reply is lost and its cost unknown | Mark as `uncertain`; it can't be recovered |
| The app stops between stages | The trial stays active and blocks that reviewer's next start | Startup reconciliation (Turn 6) |
| The database is unavailable | A clear error. Nothing new can begin, because attempts must be saved first | Stopping later stages (Turn 6) |
| The trial ends with an `uncertain` attempt | The attempt can no longer be resolved, because its role is closed | Rule for late results (Turn 6) |

A null character can't be stored by PostgreSQL. A reply containing one is rejected as invalid, and any raw null character is replaced with `�` in the saved text.

## Migrations

- Apply them with `alembic upgrade head`. The app never migrates by itself; it reports `needs_migration`.
- Change the schema only by adding a migration. Never edit one that has been applied to a shared database.
- Downgrades are refused, because they would delete trial records. Take a backup before migrating a database that matters.
