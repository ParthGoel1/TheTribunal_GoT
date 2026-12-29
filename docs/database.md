# Trial records in PostgreSQL

Schema: `backend/app/migrations/versions`. Application access: `backend/app/store.py`. Sign-in: `access.py`. Running and settling trials: `worker.py`, `execution.py` and `reconciliation.py`. The API is described in [api.md](api.md). Covers FR-04, FR-08 to FR-10, FR-18, FR-19, AC-11, AC-18, AC-23 and AC-24.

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
    MODEL_CALLS ||--o{ CALL_ADDENDA : "may be followed by"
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
| `model_calls` | One row per attempt: requested and returned model, original reply, validation issues, provider, finish reason, requested settings, tokens, latency, HTTP status, requested wait, and actual, estimated and reserved cost. |
| `inference_budgets` | Limits for paid calls. Rows are only added, and the latest one applies. |
| `call_addenda` | What became known about a call after its outcome was recorded: a late reply, or later usage and cost. Rows are only added. |
| `human_judgments` | The reviewer's own optional verdict and reasoning, apart from every AI result. One row per trial, with the dates of the first and latest save. |

Sample results are never stored here.

## Allowed state changes

- **Trial:** `queued` → `running_advocates` → `running_judges` → `completed` or `completed_recovered`. Any unfinished state can become `failed`. A finished trial never restarts.
- **Role:** `pending` → `running` → `succeeded`, `failed` or `uncertain`. `failed` can run once more. An advocate that is `failed` or `uncertain` can become `recovered`.
- **Attempt:** `pending` → `received` → `succeeded` or `failed`. A call without a reply goes from `pending` to `failed` (certainly no result, or `not_sent`) or `uncertain` (unknown). An `uncertain` attempt can still receive its reply while its trial runs. After that, nothing about an attempt changes.

## What PostgreSQL enforces by itself

Constraints and triggers apply these rules, so a bug in the application can't break them.

- One unfinished trial per reviewer, and one unfinished **paid** trial across all reviewers, even when several starts arrive together.
- At most two attempts per role, and one unresolved and one successful attempt at most.
- Judges start only with four saved arguments; a trial completes only with seven saved results.
- A trial with a reused argument can end only as `completed_recovered`, never `completed`.
- A reused argument must be an exact copy from the same reviewer, role, model and snapshot, in a trial that completed without reusing anything, and only if the reviewer allowed it. Two snapshots also agree if they differ only in [when calls are sent](inference.md#when-calls-are-sent). The app compares the provider and requested settings too. Judgments can't be reused.
- A trial can't be marked failed while a role is still running.
- Snapshots, trial setup, accepted outputs, saved replies and finished attempts can't be changed. No attempt of a finished trial can change at all. Trials, roles, attempts, snapshots and addenda can't be deleted.
- Addenda can't be changed. A late reply is accepted only for an `uncertain` attempt of a finished trial, and only once.
- Every role and attempt uses the model assigned at the start.
- No paid trial or attempt is saved unless the budget covers its reservation (see [inference.md](inference.md)). A simulated trial can't have a cost.
- Paid trials and attempts can only be saved by a `READ COMMITTED` transaction. Others are refused with `unsafe_isolation`.
- Only a `pending` attempt can become `not_sent`, only with a cost of zero, and only if nothing from a provider is on record for it.
- A human judgment belongs to the owner of its trial, and needs a completed or recovered one. Its trial, owner and first date can't change, and reasoning can't be blank. Only completed trials can be published.

The rules hold for every account that can only read and write rows. The administrator's account owns the tables and could still disable triggers. The hosted app therefore uses `tribunal_app`, whose rights are listed in `backend/app/database_access.py`. A new table needs an entry there, and a test fails without one. A local database usually has only the administrator's account.

## Making a call safely

1. `begin_attempt` commits a `pending` row before anything is sent.
2. The deadline is checked again. A call that no longer fits is saved as `not_sent`, and nothing is sent. Otherwise the call is made, once.
3. `record_reply` commits the reply exactly as it arrived, before it is checked.
4. `record_success` or `record_failure` saves the outcome of the check with the role. A call without a reply uses `record_failure` or `record_uncertain` instead.

If a save fails for a temporary reason, only the save is repeated, for at most 40 seconds, with the same attempt ID. An identical save changes nothing, and a contradictory one is refused. A permanent refusal, such as a broken constraint or a missing table, is not repeated. If it concerns a reply, the text is saved once more without its details.

**Provider details** (model name, request ID, tokens, time and cost) are cleaned before saving. A negative, oversized, non-finite or wrongly typed value becomes unknown, never zero, and only its name is logged. Costs are rounded up to eight decimal places.

| Result of the call | Meaning | Next step |
|---|---|---|
| Valid reply | `succeeded` | Done |
| Reply that breaks the contract | `failed` | One retry: same model, whole original prompt, plus our own list of format problems. None if the reply was cut off by its length limit |
| The provider refused before any work, or couldn't be reached | `failed` | One retry with the same prompt after a wait, unless the problem is lasting. [inference.md](inference.md) lists every case |
| No time was left to send it | `failed` (`not_sent`) | The trial ends. It cost nothing |
| Timeout, lost connection, or an error after or during the answer | `uncertain` | **Never repeated**, because it may have been answered and billed |

If an advocate still has no argument and the reviewer allowed it, the latest compatible earlier argument is reused. Otherwise the trial fails once the other calls have finished. Their results are kept.

## Interrupted trials

A runner holds a PostgreSQL advisory lock on its trial, which PostgreSQL releases if the process dies. The app looks for unfinished trials without a runner when it starts and every 30 seconds after that, so an outage at startup or during a trial is covered too. A stopping server gives its trials 20 seconds to finish.

**A free lock doesn't prove that a runner is gone.** A healthy runner loses its lock with its connection, and a provider may still answer after a runner has died. So the app also waits, by PostgreSQL's clock:

| Last saved step | Settled after |
|---|---|
| A call without a result | The trial's own call timeout (90 seconds by default) plus one minute |
| Anything else | The longest wait before a retry (65 seconds by default) plus one minute |
| A new queued trial | One minute |
| The runner gave up in this same process, after all its calls returned | At once |

One minute covers the longest a healthy runner may need to save a step. Until then the trial stays active, so no other paid trial can start. After a crash or restart, a reviewer therefore waits up to about three minutes: the call timeout, the minute, and up to 30 seconds until the next check.

| Found | Becomes |
|---|---|
| Completed results | Kept unchanged |
| Reply saved but not yet checked | Checked now: `succeeded` or `failed` |
| Attempt recorded, no reply saved | `uncertain` |
| Role never started | Stays `pending`: nothing was sent |
| All seven results saved | The trial is completed |
| Anything else | The trial fails as `interrupted`, or as `storage_failed` if this process gave up because it couldn't save. The reviewer can start another |

Reconciliation never calls a model and never resumes a trial. An unexpected error is logged by type, and the next check still runs.

## What can't be known

**The app does not guarantee that a provider processes each request exactly once.** It guarantees that it never sends a second request while the outcome of the first is unknown. In these cases the attempt stays `uncertain` and its cost stays unknown:

- The app stopped after recording an attempt, or couldn't save that it was never sent. It may have stopped just before sending, while waiting, or after a reply arrived but before it was saved.
- The call timed out or the connection dropped. The provider may have finished and charged for it.
- Storage stayed unavailable for longer than the repeated saves lasted, so a reply held only in memory was lost.

The provider's own usage records are the only way to settle such a cost.

**What the paid limit can guarantee:** no second paid trial starts while an unfinished trial may have a call within its timeout. After a timeout the app stops waiting, but only the provider decides whether it also stops working and charging. Such a call stays `uncertain` with an unknown cost. If storage fails for most of a minute while a runner has also lost its lock, the trial can still be settled early. No call is repeated then, and late replies are kept as described below.

## Later information

An attempt keeps its original outcome. Anything learned later is a new row in `call_addenda`:

- **Late reply:** the reply arrived after the trial had been settled. `record_reply` keeps it there and raises `TrialEnded`, so the runner stops. It never becomes a result.
- **Provider record:** usage or cost found later, added with `record_correction`. The caller chooses the ID, so a repeat adds nothing. The owner's `manage_budget settle` command uses it.

A corrected cost is the **whole** cost of the call. The latest one replaces earlier ones. To total costs, add up `latest_cost_usd` from the `call_costs` view, never the addenda themselves. The view also says whether a cost was `reported` or `corrected`, is `unknown`, or is zero because the call was `not_sent`. The API and the budget use it. `TrialRecord.known_cost_usd` stays as recorded during the trial, and `latest_known_cost_usd` includes corrections.

## Time limits

| Limit | Value | Reason |
|---|---|---|
| Connecting | 3 seconds | A reachable server answers in milliseconds |
| Waiting for a free connection | 5 seconds | The app has 15, so a longer wait means something is wrong |
| One statement | 5 seconds | Every query here is small; normal ones take milliseconds |
| Waiting for a lock | 3 seconds | Locks are held for one short transaction |
| Idle inside a transaction | 15 seconds | Frees the locks of an app that stopped halfway |
| No answer at all | 8 seconds, in the client | A frozen server can't apply its own limits. The connection is then closed |
| Keepalive | After 30 idle seconds, then 3 tries 10 seconds apart | Both sides notice a vanished partner in about a minute, so its lock is released |
| Repeating a save | 40 seconds | With the last try it stays within the one-minute margin above |

PostgreSQL applies the limits per connection (`database.py`). Migrations have no statement limit, but wait at most 10 seconds for a lock. On systems other than Linux, unanswered network data is noticed by the 8-second limit instead of `tcp_user_timeout`.

## Replies PostgreSQL can't store as text

Null characters and unpaired surrogates can't be stored as PostgreSQL text. A reply containing one keeps its exact bytes in `response_original` (UTF-8, with surrogates passed through), while `response_text` has `�` in their place. `AttemptRecord.original_text` returns the exact reply. The failed check is recorded separately in `validation_issues`.

## Isolation level

Budget decisions wait for a lock and then read what others have committed. That works only with `READ COMMITTED`, where every statement sees the latest state. With `REPEATABLE READ` or `SERIALIZABLE`, a transaction would go on seeing the state in which it began.

- The app sets the level for each of its connections, whatever the server's default is.
- PostgreSQL checks it again in the triggers for paid trials and attempts (migration `0007`), so another program or a manual `psql` session can't avoid it.
- A new limit or a corrected cost takes the same lock. A decision either comes first, or waits and counts it.
- Costs saved with a reply don't take the lock, because the reply's row and the lock could then wait for each other. Until such a cost is committed, the call's reservation counts.

**What remains:** a call that was already sent can't be taken back. If a cost turns out higher afterwards, at most the calls allowed before that are affected, and the next one is refused.

## Migrations

| Migration | Adds |
|---|---|
| `0001` to `0003` | Records and rules, recovery, reviewer access |
| `0004` | Later information about calls |
| `0005` | Budget, reservations and fuller call records |
| `0006` | `not_sent` attempts |
| `0007` | The isolation rule, and the lock for new limits and corrected costs |
| `0008` | Rules for human judgments. The table itself exists since `0001` |
| `0009` | `rate_limit_reason` for calls, and reuse of arguments across schedules (`snapshots_agree`) |

No migration changes an existing row. Older paid calls therefore have no reservation: see [older paid records](inference.md#older-paid-records).

**With `0007`, the app of Turn 9 still shows every stored trial.** It refuses new trials and judgments and says that the setup isn't finished, until `0008` is applied.

**Apply `0009` before the app of Turn 11.1 is deployed**, because the new app can't show any trial without it. With `0009`, the app of Turn 11 still shows every trial, but refuses new trials and judgments. `tools.hosted allow-previous-app` lifts that by changing the recorded version, for which `0009` can be applied again. See [the deployment steps](hosting.md#deploying-turn-111).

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

Then point `TRIBUNAL_DATABASE_URL` at `tribunal_restored`, start the app version that matches the backup, and check that the foot of the page shows "Trial storage is ready".

- A backup holds private trials and the case text. Store it as carefully as the database; `*.dump` is ignored by Git.
- Trials that were running when the backup was taken are settled as `interrupted`.
- Calls made after the backup are missing from it, although they may have been billed. Compare with the provider's records before trusting cost totals.
- The hosted database has no automatic backups. See [hosting.md](hosting.md#backups).

## Connection requirement

The lock needs a direct connection or session pooling. Transaction pooling, such as PgBouncer's transaction mode, would release it early.
