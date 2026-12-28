# Trial records in PostgreSQL

Schema: `backend/app/migrations/versions`. Application access: `backend/app/store.py`. Sign-in: `access.py`. Running and settling trials: `worker.py`, `execution.py` and `reconciliation.py`. The API is described in [api.md](api.md). Covers FR-04, FR-08 to FR-10, FR-18, FR-19, AC-18, AC-23 and AC-24.

## Entities

```mermaid
erDiagram
    REVIEWERS ||--o{ TRIALS : owns
    REVIEWERS ||--o{ ACCESS_CODES : "signs in with"
    ACCESS_CODES ||--o{ SESSIONS : opens
    SNAPSHOTS ||--o{ TRIALS : "fixes the content of"
    TRIALS ||--|{ ROLE_EXECUTIONS : "has seven"
    ROLE_EXECUTIONS ||--o{ MODEL_CALLS : "is attempted by"
    MODEL_CALLS |o--o| ROLE_EXECUTIONS : "is accepted by"
    TRIALS ||--o| HUMAN_JUDGMENTS : "may have"
```

| Table | Holds |
|---|---|
| `reviewers` | A persistent identity with a private label and role. It doesn't depend on codes or sessions. |
| `access_codes` | Hashes of access codes, never the codes. A replaced or revoked code stops working but stays on record. |
| `sessions` | Hashes of session tokens, with their expiry. |
| `snapshots` | The exact case, profiles, prompts, schemas and settings, stored once per SHA-256 hash. |
| `trials` | Owner, snapshot, version, model configuration, status, timestamps, publication time, and whether the models were synthetic. |
| `role_executions` | One row for each of the seven roles: assigned model, status, accepted output, and the source attempt if an argument was reused. |
| `model_calls` | One row per attempt: requested and returned model, original reply, validation issues, tokens, latency, and actual, estimated and reserved cost. |
| `human_judgments` | The reviewer's own optional verdict, apart from every AI result. No feature uses it yet. |

Sample results are never stored here.

## Allowed state changes

- **Trial:** `queued` → `running_advocates` → `running_judges` → `completed` or `completed_recovered`. Any unfinished state can become `failed`. A finished trial never restarts.
- **Role:** `pending` → `running` → `succeeded`, `failed` or `uncertain`. `failed` can run once more. An advocate that is `failed` or `uncertain` can become `recovered`.
- **Attempt:** `pending` → `received` → `succeeded` or `failed`. A call without a reply goes from `pending` to `failed` (certainly no result) or `uncertain` (unknown). An `uncertain` attempt can still receive its reply while its trial runs.

## What PostgreSQL enforces by itself

Constraints and triggers apply these rules, so a bug in the application can't break them.

- One unfinished trial per reviewer, and one unfinished **paid** trial across all reviewers, even when several starts arrive together.
- At most two attempts per role, and one unresolved and one successful attempt at most.
- Judges start only with four saved arguments; a trial completes only with seven saved results.
- A trial with a reused argument can end only as `completed_recovered`, never `completed`.
- A reused argument must be an exact copy from the same reviewer, role, model and snapshot, in a trial that completed without reusing anything, and only if the reviewer allowed it. Judgments can't be reused.
- A trial can't be marked failed while a role is still running.
- Snapshots, trial setup, accepted outputs, saved replies and finished attempts can't be changed. Trials, roles, attempts and snapshots can't be deleted.
- Every role and attempt uses the model assigned at the start.
- A human judgment belongs to the owner of its trial. Only completed trials can be published.

The database's owner account can still disable triggers. A hosted database should give the application a more limited account; that is not set up yet.

## Making a call safely

1. `begin_attempt` commits a `pending` row before anything is sent.
2. The call is made, once.
3. `record_reply` commits the reply exactly as it arrived, before it is checked.
4. `record_success` or `record_failure` saves the outcome of the check with the role. A call without a reply uses `record_failure` or `record_uncertain` instead.

If a save fails, only the save is repeated, for about 30 seconds, with the same attempt ID. An identical save changes nothing, and a contradictory one is refused.

| Result of the call | Meaning | Next step |
|---|---|---|
| Valid reply | `succeeded` | Done |
| Reply that breaks the contract | `failed` | One retry: same model, whole original prompt, plus our own list of format problems |
| The provider refused, or the request was never sent | `failed` | One retry with the same prompt, unless the refusal is permanent |
| Timeout, lost connection or unexpected error after sending | `uncertain` | **Never repeated**, because it may have been answered and billed |

If an advocate still has no argument and the reviewer allowed it, the latest compatible earlier argument is reused. Otherwise the trial fails once the other calls have finished. Their results are kept.

## Interrupted trials

A runner holds a PostgreSQL advisory lock on its trial, which PostgreSQL releases if the process dies. The app looks for unfinished trials without a runner when it starts and every 30 seconds after that, so an outage at startup or during a trial is covered too. A trial that another live process is running is left alone. New queued trials get one minute to be picked up. A stopping server gives its trials 20 seconds to finish.

| Found | Becomes |
|---|---|
| Completed results | Kept unchanged |
| Reply saved but not yet checked | Checked now: `succeeded` or `failed` |
| Attempt recorded, no reply saved | `uncertain` |
| Role never started | Stays `pending`: nothing was sent |
| All seven results saved | The trial is completed |
| Anything else | The trial fails as `interrupted`, and the reviewer can start another |

Reconciliation never calls a model and never resumes a trial.

## What can't be known

**The app does not guarantee that a provider processes each request exactly once.** It guarantees that it never sends a second request while the outcome of the first is unknown. In these cases the attempt stays `uncertain` and its cost stays unknown:

- The app stopped after recording an attempt. It may have stopped just before sending, while waiting, or after a reply arrived but before it was saved.
- The call timed out or the connection dropped. The provider may have finished and charged for it.
- Storage stayed unavailable for longer than the repeated saves lasted, so a reply held only in memory was lost.

The provider's own usage records are the only way to settle such a cost. An attempt can't be changed after its trial ends, so any correction belongs in a separate record.

## Replies PostgreSQL can't store as text

Null characters and unpaired surrogates can't be stored as PostgreSQL text. A reply containing one keeps its exact bytes in `response_original` (UTF-8, with surrogates passed through), while `response_text` has `�` in their place. `AttemptRecord.original_text` returns the exact reply. The failed check is recorded separately in `validation_issues`.

## Migrations

- Apply them with `alembic upgrade head`. The app never migrates by itself; it reports `needs_migration`.
- Change the schema only by adding a migration. Never edit one that has been applied to a shared database.
- Migrations only go forward, because a downgrade would delete trial records. The way back is a backup.

## Backup and recovery

These commands were run on 28 December 2026 against stored sample trials, and the restored copy was identical. They use the local database from the README.

**Before each migration of a database that matters**, stop the app and save a backup outside the repository:

```bash
docker exec tribunal-db pg_dump --username tribunal --format custom tribunal > ~/tribunal.dump
```

**To recover**, restore into a new database. Never restore over the old one.

```bash
docker exec tribunal-db createdb --username tribunal tribunal_restored
```

```bash
docker exec --interactive tribunal-db pg_restore --username tribunal --dbname tribunal_restored --exit-on-error --single-transaction < ~/tribunal.dump
```

Then point `TRIBUNAL_DATABASE_URL` at `tribunal_restored`, start the app version that matches the backup, and check that **Service status** shows "Trial storage is ready".

- A backup holds private trials and the case text. Store it as carefully as the database; `*.dump` is ignored by Git.
- Trials that were running when the backup was taken are settled as `interrupted`.
- Calls made after the backup are missing from it, although they may have been billed. Compare with the provider's records before trusting cost totals.
- A hosted database also needs automatic backups. That depends on the plan chosen (see [hosting.md](hosting.md)).

## Connection requirement

The lock needs a direct connection or session pooling. Transaction pooling, such as PgBouncer's transaction mode, would release it early.
