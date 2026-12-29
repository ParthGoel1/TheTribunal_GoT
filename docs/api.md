# API and access

Code: `backend/app/session_api.py`, `trial_api.py`, `case_api.py`, `access.py`, `http_rules.py` and `worker.py`. The exports are in `exports.py` and the rerun checks in `reruns.py`. Covers FR-04, FR-11 to FR-14, FR-16, FR-19, NFR-02, NFR-07, AC-05, AC-12 to AC-14, AC-16, AC-17 and AC-26. Publishing real trials (FR-20) is deferred by DEC-77, so no endpoint shows a real trial publicly.

## Endpoints

| Endpoint | Sign-in | Purpose |
|---|---|---|
| `GET /api/health` | No | The process is alive. It doesn't check the database. |
| `GET /api/storage` | No | Whether trials can be saved. |
| `GET /api/models`, `POST /api/configuration-checks` | No | The model list, and a check of a setup. `default_assignments` holds the approved model of each role in both versions, or `null`. `underlying_model` is the same for every name of one model. |
| `POST /api/sample-trials` | No | Sample results on an invented case. Nothing is saved. |
| `GET /api/session` | No | Whether the caller is `signed_in` or `signed_out`, or sign-in is `unavailable`. |
| `POST /api/session` | No | Sign in with `{"code": "…"}`. |
| `DELETE /api/session` | No | Sign out. Harmless without a session. |
| `GET /api/case` | **Yes** | The case, participant profiles and snapshot hash, and `background`: paragraphs for readers who are new to the story, or `null`. A trial’s own case never has it. |
| `POST /api/trial-estimates` | **Yes** | The estimated and reserved cost of a setup, and whether it would be refused now. Starts and saves nothing. |
| `POST /api/trials` | **Yes** | Save a trial and start it. Answers 202 with `trial_id` before the trial finishes. |
| `GET /api/trials?limit=20&before=ID` | **Yes** | The reviewer's own trials, newest first. `next` is the `before` value of the next page. |
| `GET /api/trials/{id}` | **Yes** | Status, progress, results, attempts, model IDs, time and cost, the title and question of its case, and the reviewer's judgment. Never calls a model. |
| `GET /api/trials/{id}/case` | **Yes** | The case and profiles exactly as this trial used them, read from its snapshot. |
| `PUT /api/trials/{id}/human-judgment` | **Yes** | Save the reviewer's own judgment of a completed trial, or replace it. |
| `GET /api/trials/{id}/protocol` | **Yes** | Download the setup, arguments, judgments and versions of an ended trial as JSON. |
| `GET /api/trials/{id}/ledger` | **Yes** | Download every model call of an ended trial with its outcome, time, tokens and cost as JSON. |
| `GET /api/trials/{id}/rerun` | **Yes** | The original setup, what prevents a rerun now, and the current estimate. Starts and saves nothing. |
| `POST /api/trials/{id}/rerun` | **Yes** | Start a new trial with the same setup. Answers 202 with its `trial_id`. |

A test checks that every `/api` endpoint outside the public list refuses visitors, so a new endpoint can't be left open by accident. Prompts have no endpoint. Of a snapshot, only the case and profiles can be read, and only by the owner of a trial that used it.

### Starting a trial

```json
{
  "request_id": "a UUID chosen by the browser for this start",
  "mode": "single_model",
  "assignments": {"jon_snow": "synthetic/model-1", "…": "all seven roles"},
  "recovery_allowed": false,
  "behavior": "completed"
}
```

- Repeating a request with the same `request_id` returns the same trial, so a double click or a lost answer can't start two.
- `behavior` chooses what the fake model does. It isn't stored with the trial. With real models, a request that contains it is refused.
- The server checks the sign-in, the models, the case files and the database itself, whatever the form checked before.

### Saving a human judgment

```json
{"verdict": "UNDECIDED", "reasoning": "optional, up to 5,000 characters"}
```

- `verdict` is `JUSTIFIED`, `NOT JUSTIFIED` or `UNDECIDED`. Skipping sends nothing, so it can't be confused with `UNDECIDED`.
- The answer has `verdict`, `reasoning`, `created_at` and `updated_at`. Empty reasoning is saved as `null`.
- Each trial has at most one judgment. Saving again replaces it and keeps `created_at`; earlier versions aren't kept. Repeating the same request changes nothing, so a retry after a lost answer is safe.
- Only the owner of the trial can save or read it, not even the project owner. It isn't logged and never reaches a prompt.
- A trial that is still running or has failed answers 409 `trial_not_completed`.

### Comparing two trials

There is no comparison endpoint. The page reads both trials with `GET /api/trials/{id}`, so ownership is checked as usual and no model is called. Three fields help it:

- `versions` in a trial has the hashes of its case, prompts, output format and settings. Different hashes are shown as a limit of the comparison. The settings leave out when calls are sent.
- `schedule` says when calls were sent: how many at once, for which models fewer, and how long the waits were. A difference is mentioned, but it changes nothing that anyone was asked.
- `clean_experiment` in the list says whether a trial is completed, reused no argument, and has no unconfirmed source. Only these are offered at first.

### Exports

| File | `schema_name` | Contents |
|---|---|---|
| `tribunal-protocol-DATE-ID.json` | `tribunal.trial-protocol` | The trial, the case with its hashes, every participant with model, status and original output, and the cost |
| `tribunal-ledger-DATE-ID.json` | `tribunal.model-calls` | Every recorded attempt, including failed and unsent ones, and the totals |

- The protocol has the trial's `schedule`, and each call in the ledger a `rate_limit_reason`. Both were added in Turn 11.1.
- `schema_version` changes when a field changes its meaning or disappears. The ledger has `1.0`. The protocol has `1.1` since Turn 11.1, because `versions.settings` no longer covers when calls were sent. That hash therefore differs from the one in a protocol downloaded earlier.
- `null` means unknown or not available, never zero. Each total has the `known` sum and says whether it is `complete`.
- Amounts in USD are text, so no program rounds them.
- **Reasoning tokens are part of the output tokens**, as the name `reasoning_included_in_output` says. Never add the two.
- `not_included` lists what is missing on purpose: the charge sheet, profiles and prompts, rejected or late replies, the providers' references, the human judgment and who the reviewer is.
- An export only reads. A running trial answers 409 `trial_running`.
- **Keep the files private.** The arguments can quote the official case.

### Running a trial again

Opening an old trial is a replay: it shows saved results and is free. A rerun is a new trial that asks the models again.

`GET /api/trials/{id}/rerun` has the setup, `obstacles` and an `estimate`. The estimate is `null` when there is an obstacle. To start it, send:

```json
{"request_id": "a UUID chosen by the browser for this start", "confirmed": true}
```

- The setup can't be sent along. It always comes from the original trial, and no model is ever replaced.
- Everything is checked again at the start, with the same budget, limits and rule of one trial at a time as any other start. Repeating the same `request_id` returns the same trial.
- The new trial never reuses earlier arguments. The original and its human judgment don't change, and the judgment isn't copied.
- Any trial that has ended can be run again, including a failed one.
- `schedule_changed` says that calls would now be sent at other times than in the original. That is no obstacle, and the page mentions it before the start. The new trial then has its own snapshot.

| Obstacle | Meaning |
|---|---|
| `live_only`, `simulation_only` | The server now runs only the other kind of trial |
| `case_changed`, `prompts_changed`, `output_format_changed`, `settings_changed` | The current version isn't the one the original used |
| `model_unavailable` | A model is no longer approved |
| `model_changed` | A model has the same ID but another identity, provider or settings |

A changed price is no obstacle, because the estimate uses current prices.

### Errors

Errors have the form `{"detail": {"code": "…", "message": "…"}}`. The interface acts on the code. No error repeats the caller's input, a model's text or a database message.

| Status | Codes |
|---|---|
| 401 | `sign_in_required`, `session_ended`, `code_rejected` |
| 403 | `cross_site_request` |
| 404 | `trial_not_found`: missing, malformed and other people's trials look the same |
| 409 | `trial_not_completed`, `trial_running`, `rerun_incompatible` (with `obstacles`), `active_trial` (with the reviewer's own `trial_id`), `tribunal_busy` (no ID), `try_again`, `budget_refused` |
| 422 | `request_invalid`, `configuration_invalid` (both with `issues`), `simulation_only` |
| 429 | `too_many_attempts` (with `Retry-After`), `trial_limit_reached` |
| 503 | `storage_unavailable`, `case_assets_…`, `live_models_unavailable` |

### Costs in answers

- A trial's `cost` has the known total, whether it is complete, the estimate and the reservation. An attempt's `cost` also has a `status`: `reported`, `corrected`, `not_sent` (it cost nothing) or `unknown`. Both are `null` for a simulated trial.
- **`maximum_usd` is the reservation**, a cautious calculation. Despite its name, it is no guaranteed limit on the real cost. While a cost is unknown, this amount counts instead.
- An estimate for synthetic models has `"synthetic": true`, because its prices are invented.
- `budget_refused` never says how much is left. Only the owner sees the budget.

### Who gave the answers

`identity` says whether the approved model and provider are known to have answered.

| Value | Role | Trial |
|---|---|---|
| `simulated` | A fake model answered | The same |
| `verified` | The answer named the approved model and provider | All seven results are verified |
| `unverified` | A name was missing or unusable, or nobody had reviewed the model's identity | At least one result isn't verified |
| `conflicting` | Later information names another model or provider | Shown as `unverified` |
| `null` | No result | Not all seven results exist |

How real calls work and what they may cost is described in [inference.md](inference.md).

## Reviewers and access codes

A reviewer is a permanent record that owns trials. Codes and sessions only prove who someone is, so replacing a code or signing out never affects history.

There is no web page for managing reviewers. **For the hosted site, use the tool in [hosting.md](hosting.md#4-create-the-reviewers-terminal).** For a local database, run these from `backend/`, with `TRIBUNAL_DATABASE_URL` set to the right database:

```bash
uv run python -m app.manage_reviewers add "Course reviewer"
```

```bash
uv run python -m app.manage_reviewers list
```

```bash
uv run python -m app.manage_reviewers new-code REVIEWER_ID
```

```bash
uv run python -m app.manage_reviewers revoke REVIEWER_ID
```

- `add` creates a **new** reviewer each time. Use `new-code` for someone who lost their code. Add `--owner` for the project owner.
- A code is shown once. Give it to the reviewer privately, and don't save the terminal output.
- `new-code` and `revoke` end the reviewer's sessions at once. A trial that is already running finishes.
- Revoking is final in this tool. The trials are kept.

## How access is protected

| Part | Rule |
|---|---|
| Codes | Random, with 100 secret bits. Only a salted scrypt hash is stored. An unknown code takes as long to refuse as a wrong one. |
| Sessions | A random token in the cookie; only its SHA-256 hash is stored. They last 12 hours, however active the reviewer is. |
| Cookie | `__Host-tribunal_session`: `Secure`, `HttpOnly`, `SameSite=Strict`. Scripts can't read it, and other sites can't send it. |
| Requests from other sites | Every request that changes something is refused if `Sec-Fetch-Site` or `Origin` shows that another site sent it. |
| Failed sign-ins | At most 10 per visitor and 100 in total in 15 minutes. A visitor is an IPv4 address or an IPv6 network (`/64`). |
| Every answer | A content policy that allows only this site's own files, no framing, HTTPS only, and no content guessing. The automatic API pages are switched off. |
| Ownership | Every query for a trial includes the reviewer's ID. |
| Caching | Every API answer has `Cache-Control: no-store`. |

Limits to know about:

- **Behind a hosting proxy, all visitors look like one address.** `TRIBUNAL_CLIENT_ADDRESS_HEADER` names the header that holds the real one. Use only a header that visitors can't set themselves. On Render that is `CF-Connecting-IP`; `X-Forwarded-For` and `True-Client-IP` can be invented. Without the setting, ten failures block everyone's sign-in for 15 minutes.
- Someone with ten or more addresses can still reach the total of 100 and block new sign-ins for 15 minutes. People who are signed in aren't affected.
- The counts are in memory. A restart clears them, and a second process would keep its own.
- The cookie is always `Secure`. Chrome accepts that on `http://localhost`; Safari may not, and wasn't tested. A deployment needs HTTPS.

## Running a trial in the background

```text
POST /api/trials ── save the trial ── 202 with its ID
                         │
                         └─ TrialRunner task ── claim the trial (PostgreSQL lock)
                                                      │
                                          four advocates ── three judges
                                                      │
GET /api/trials/{id} ◄──────── every step is saved in PostgreSQL
```

- The trial is a task in the server process, separate from the request. Closing the page doesn't stop it.
- The page asks for the state again until the trial ends. The answers come from PostgreSQL, so a reload continues where the trial is.
- The lock and the saved status stop a trial from running twice, even with two processes. Reconciliation leaves a trial alone while its lock is held or its calls may still be answered.
- When the server stops, running trials get 20 seconds to finish. Any other trial stays active until its calls must have ended, usually within three minutes. It is then settled as `interrupted` and is never resumed (see [database.md](database.md)).
- There is no queue: one trial per reviewer runs at a time, in one process.
