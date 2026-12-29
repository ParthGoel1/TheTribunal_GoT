# Paid model calls

How the app will call real models through OpenRouter, what may be spent, and what happens when a call fails. Code: `openrouter.py`, `live.py`, `model_config.py`, `costs.py`, `budget.py`, `pipeline.py` and `execution.py` in `backend/app`. Covers FR-02, FR-08, FR-10, NFR-01 to NFR-03, AC-03, AC-09, AC-11, AC-18 and AC-27.

**Status: accepted on 28 December 2026 for offline behavior.** On the same day, 14 live calls with an invented case succeeded, two for each approved model ([evidence](verification.md#live-results)). The owner then approved one trial of each version with the official case, and both completed ([evidence](verification.md#official-case-results)). One real failure was seen, an HTTP 429, and its retry worked. Timeouts, refusals and cut-off answers have not been seen live. The answers in the tests are still invented from OpenRouter's documentation.

## The path of one call

```text
pipeline ── begin ──► StoreJournal ── reservation for this exact prompt ──► PostgreSQL
                                                                               │ covered by the trial and the budget?
                                                     no: nothing is sent ◄─────┤
                                                                               ▼ yes: attempt and reservation are saved
still enough time? ── no: recorded as not sent
        ▼ yes
OpenRouterClient ── one HTTPS request ──► OpenRouter ──► one approved provider
        │
        ├─ Reply           saved first, then checked against the contract
        ├─ ModelError      certain failure, with whatever is known about usage and cost
        └─ OutcomeUnknown  may have been answered and billed, so it is never repeated
```

The workflow is the same for simulated and real trials. Only the injected `ModelClient` differs.

## Switching real models on

All of these are needed. A key alone does nothing.

| Condition | If it is missing |
|---|---|
| `TRIBUNAL_LIVE_INFERENCE=enabled` | Trials are simulated. This is the default |
| `OPENROUTER_API_KEY` and `TRIBUNAL_DATABASE_URL` | The app refuses to start |
| Approved models in `backend/app/live_models.json` | The app refuses to start. The seven of DEC-62 are listed |
| A budget in the database | The app starts and refuses every paid trial |

With real models, a request that sets `behavior` is refused, and public samples disappear.

## Approved models

Each entry holds the exact ID, name, status, the single approved provider, prices with the date they were checked, context and output limits, supported parameters and reasoning settings. A model can be used only if it is `approved`, priced, tied to a provider, supports strict JSON output and every setting we send, and has a bounded output. Otherwise the form shows it, disabled, with the reason. New entries start as `proposed`.

**Which model it really is:** `underlying_model` gives every name, dated version, variant and provider of one model the same value. `canonical_slug` and `aliases` list the other names that answers may use. Version 2 needs seven different underlying models. The server checks this for estimates and starts, whatever the form checked. An entry without an `underlying_model` can't be used, and a list in which one name stands for two models is refused.

**The code can't tell whether these entries are true.** Two unrelated names for the same weights would pass. Before Turn 8B a person must check, for each entry: the developer's own page for the model, whether the ID is an alias or moves to newer versions, the canonical slug, and that no two entries are the same model, a renamed copy or a mere variant. Whether two versions of one family are different enough is the owner's decision.

The entries in use are saved with each trial, so later price changes don't alter old records.

## What is sent

- One fixed address. Redirects and proxy settings of the machine are ignored, and no name, email or site address is included.
- The approved model and only its approved provider, without fallback. Providers that ignore a setting, keep prompts for training, or cost more than the approved price are excluded.
- The contract as a strict JSON schema, the output limit, and temperature and reasoning settings if the model has them.

### Who answered

| The answer | What happens |
|---|---|
| Names the approved model and provider | Used, and `verified` |
| Leaves out either name, or gives something unusable | Used, but `unverified`. The role and the trial say so |
| Names another model or provider | Saved, never used |

- A trial is `verified` only if all seven results are. `comparable_trials` lists only those, and simulated trials only by themselves.
- **Failed attempts** don't matter, because they gave no result. **A reused argument** brings the identity of its original call. **Later information** can turn a result into `conflicting`, but can't verify one.
- This is worked out from the stored answers and the registry entry saved with the trial, so a replay says the same and older trials are covered. Trials whose entry has no underlying model are `unverified`.
- An unusable name, such as a number, is stored like a missing one, with a warning in the log.

## Costs

- **Estimated:** four bytes per token and half of the output limit. A guide for people.
- **Reserved:** one token per byte, 500 tokens of overhead and the full output limit plus 50 tokens, at the highest rate that can apply. The trial counts two attempts for each role. The code and the API call this `maximum`.
- **Reported:** only what the provider says, or a later correction from its records.
- **Unknown:** the provider said nothing. It is never zero; the reservation counts until it is known.
- **Limit:** what the owner allows for this database.

Reasoning tokens are part of the output tokens. They are recorded but never added a second time. All amounts are exact decimals, rounded up.

### The reservation is not a guarantee

It is cautious, but it rests on these assumptions. None has been tested with a real provider.

| Assumption | If it is wrong |
|---|---|
| A token covers at least one byte of text | The prompt costs more |
| A provider adds at most 500 tokens around the messages and the schema | The same |
| Writing stops within 50 tokens of the limit | The answer costs more |
| Reasoning counts within the output limit, or has its own limit in the registry | Reasoning is undercounted |
| The provider charges the listed prices, and OpenRouter applies our price limit | Everything can cost more |
| Four advocates write about four bytes per token | A judge's prompt turns out longer. `<` is escaped as six bytes, so an extreme argument can multiply it |

So there are further checks. Every attempt is calculated again with its real prompt and refused if it no longer fits. A charge above its reservation counts in full and stops the next call. **Calls already sent can't be recalled,** so up to four running calls can exceed the limit by whatever they cost beyond their reservations. Only the hard limit on the provider's key covers that.

### Worked examples

These use the real case (sizes only) and the **invented** prices of the synthetic list, with a 2,000-token output limit. They say nothing about real models.

One advocate, `model-4`, at $0.30 per million tokens read and $1.20 written. The prompt and schema take 9,557 bytes:

| | Read | Written | Cost |
|---|---|---|---|
| Estimate | 9,557 ÷ 4 = 2,390 tokens → $0.000717 | 1,000 tokens → $0.0012 | **$0.001917** |
| Reserved for one attempt | 9,557 + 3,000 (retry feedback) + 500 = 13,057 → $0.0039171 | 2,050 → $0.00246 | **$0.0063771** |

Whole trials:

| | Models | Estimated | Reserved at the start |
|---|---|---|---|
| Version 1 | `model-4` seven times | $0.0171 | $0.1546 |
| Version 2 | `model-1` to `model-7`, $0.10/$0.40 to $0.80/$3.20 | $0.0239 | $0.2412 |

If the Version 1 trial then really costs $0.017, the other $0.1376 is free again when it ends. If one advocate call timed out, that call keeps counting at its own reservation until its cost is known.

**The reservation is about ten times the estimate.** For one model playing all roles, it is roughly 0.40 × the price per million tokens read plus 0.029 × the price per million written. At $3 and $15, that is about $1.63: such a model could never start under the development budget, although a trial would probably cost about $0.19. Turn 8B has to choose models with this in mind.

## The budget

PostgreSQL decides, in triggers on `trials` and `model_calls`, so no code path can skip it. The rules hold for simultaneous requests because each decision holds one lock until it is saved, and because decisions from transactions with an old view of the data are refused (see [isolation level](database.md#isolation-level)).

1. **Starting a trial** needs its whole reservation: committed amounts plus this reservation must fit the limit. Each reviewer also has a number of paid trials in 24 hours.
2. **Every attempt**, including a retry, is checked again with its real prompt: the trial's charges plus this attempt must fit its reservation, and the budget must still hold.
3. **What counts** for a running trial is its reservation, or its charges if they are higher. For an ended trial it is its charges. A call of unknown cost is charged at its reservation. One that was `not_sent` is free.
4. **A later correction** replaces the unknown or earlier cost. Repeating it changes nothing.
5. **Anything unclear refuses:** no budget set, a call without a reservation, or an unreachable database.

If an attempt is refused, nothing more is sent, calls in progress finish and are saved, and the trial fails as `budget_refused`.

The owner manages it from `backend/`. Each change is a new row, so earlier limits stay on record.

```bash
uv run python -m app.manage_budget show
```

```bash
uv run python -m app.manage_budget set 1.00 --daily-trials 5 --note "Development"
```

```bash
uv run python -m app.manage_budget settle ATTEMPT_ID COST_USD
```

`set 0 --note "Stop"` prevents every further call, also in a running trial. Reviewers see the cost of their own trials and whether one is refused, never the budget.

### Older paid records

Paid calls from before migration `0005` have no reservation. If the cost of one is known, it counts. If not, nobody can say how much is spent, so **all paid work stops** until it is settled. An older paid trial that still runs keeps its place and can't send another call. To recover:

1. Stop paid trials and make a backup (see [database.md](database.md#backup-and-recovery)), then migrate.
2. Run `show`. It lists every ended call of unknown cost, also before a budget is set. "Stops all paid work" marks the older ones.
3. Wait for unfinished trials to be settled. This takes up to about three minutes after the app starts.
4. Look up each call in the activity records of the provider, by its request ID, or by its time and model. If the records clearly show no charge, use 0. If you can't tell, use a cautious amount and note why outside the app.
5. Run `settle` for each one, then `show` again. Set a budget if there is none.

`settle` adds a record and never changes the original. A mistake is corrected by settling again.

**One key serves every database (DEC-70).** The course instructor supplied it with a $5 limit, and its settings aren't the owner's to change. Each database knows only its own calls, so the shares are fixed: at most $0.80 for local development and $3.00 for hosted trials. The key's own limit is the last guard, also if the key leaks.

**The hosted budget** is set with `uv run python -m tools.hosted budget`, which refuses more than $3.00. The running site can read it but not change it (see [hosting.md](hosting.md#who-can-do-what)).

## When a call fails

Each role gets at most one retry, with the same model and the whole original prompt. A reply that breaks the format also gets our list of problems. The question is always whether work may have begun:

| Kind | Example | Retry |
|---|---|---|
| **A.** Refused before any work | 429 or 503 with a readable reason, no connection | Yes, after a wait |
| **B.** Complete reply in the wrong format | `finish_reason` is `stop`, but the JSON is wrong | Yes, at once, with feedback |
| **C.** Interrupted, perhaps billed | An error inside an answer, 502, half a text | **Never** |
| **D.** Unknown | Timeout, lost connection, unreadable answer | **Never** |

OpenRouter answers 200 as soon as a provider accepts, so an error inside such an answer says nothing about charges. It is `uncertain` whatever its code is, unless it names a lasting problem, which isn't repeated either.

| Recorded as | Cause | Retry |
|---|---|---|
| `invalid_json`, `invalid_output` | Not JSON, or JSON that breaks the contract | Yes, if the reply was complete |
| `rate_limited` | 429, or credit held by running calls (402) | Yes, after the requested wait. For 429 without one, 30 seconds (DEC-84). **For 402 only with a `Retry-After` above zero** |
| `provider_unavailable` | 503, or no connection | Yes, after the requested wait, or 2 seconds |
| `truncated` | The output limit was reached, **even if the text parses** | No: the same limit would cut it off again |
| `authentication_failed`, `insufficient_credits`, `request_rejected`, `content_refused` | Needs a person | No |
| `wrong_model`, `wrong_provider`, `model_error` | A substitute, or another certain failure | No |
| `not_sent` | No time was left when its record was saved | No. It cost nothing |
| `uncertain`: `provider_error` | An error inside an answer; 408, 500, 502, 504, 524, 529; a refusal that reports text, output tokens or a cost | **Never** |
| `uncertain`: others | Timeout, lost connection, unreadable answer | **Never** |
| A failed save | PostgreSQL | Only the save is repeated |

- A requested wait of more than 60 seconds ends the role instead of being shortened. Up to 5 random seconds are added, so roles don't return together. `X-Should-Retry: false` is obeyed.
- A failed or uncertain call can have been charged. Its text, usage and cost are saved with it, and the budget counts them. If they arrive after the trial was settled, they are kept as later information.

### When calls are sent

A trial has at most four calls running. A model can also have its own limit, `max_concurrent_calls` in `live_models.json`. **`gpt-oss-120b` has a limit of 1**, because four calls at once were refused in the owner's trial of 29 December 2026. To change it, change the number and the list's `version`. No code depends on it.

- **Version 1** asks its seven roles one after the other. **Version 2** has seven different models, so nobody waits.
- A role keeps its turn until it has a result or has failed, also while it waits for its retry.
- Taking turns shares nothing: every prompt is made exactly as before, and tests compare them.
- Once the trial has been stopped, nobody who still waits is asked.
- The limit belongs to one trial. That is enough, because only one paid trial can run at a time.

At the speeds seen so far, seven calls in turn take one to three minutes, or about seven if every one is refused once. **Seven very slow calls don't fit into 540 seconds.** The trial then ends as `deadline_passed` and keeps its results.

When the service refuses because of a limit, we save its kind and nothing else that it said:

| `rate_limit_reason` | Meaning |
|---|---|
| `provider` | The model's provider was busy or limits us |
| `account` | A limit that was set for the account |
| `new_account` | A temporary limit for new accounts |
| `held_credit` | Credit was held by calls in progress (402) |
| `unspecified` | No reason, or one we don't know |

### Time limits

| Limit | Value | Reason |
|---|---|---|
| One call | 90 seconds, provisional | To be measured in Turn 8B |
| Sending calls in a trial | 540 seconds | Two stages of two calls and one wait take at most 2 × (90 + 65 + 90) = 490 seconds, which leaves 50 for saving. Roles that take turns can need longer: see [below](#when-calls-are-sent) |

No call is sent that could still be running at the deadline. This is checked before an attempt is recorded, and again right before sending, because saving can take most of a minute. A trial that runs out of time keeps its results and fails as `deadline_passed`, or as `role_failed` if a retry no longer fitted.

- **The deadline ends sending, not the trial.** Saving the last reply and outcome can take up to 40 seconds each. If the runner is gone, reconciliation settles the trial up to about three minutes after its last saved step.
- **An attempt that was recorded but not sent** is saved as `not_sent`, which frees its reservation. If the app stops, is cancelled or can't save at that moment, nobody can tell whether it was sent. It then becomes `uncertain` and counts at its reservation.

- **Reconciliation** counts from the last saved step, not from the deadline. All roles may be waiting for a retry, so it now leaves a trial alone for the longest wait (65 seconds) plus one minute, or the call timeout plus one minute.
- **Claims** are held for the whole trial, as before.
- **Shutdown** gives trials 20 seconds, so a deployment can cut off a 90-second call. It becomes `uncertain`, isn't repeated, and keeps its reservation. Avoid deploying during a paid trial.

## What only a real call can show

**Seen on 28 December 2026:** all chosen providers accept the schema of the role tested, answers name model and provider as documented, and reported costs equal OpenRouter's records. The points about 503, errors inside an answer and refused requests are still open.

- Whether each provider accepts our JSON schemas in strict mode, for example `minItems`.
- Whether answers name the provider and model as documented, and how the price limits must be written.
- Real latency, token counts, and how close the estimates and reservations are.
- Whether providers begin work before a 503, and whether errors inside an answer are charged.
- Whether refused requests are free. Until then they count at their reservation, so many refusals can use up the budget until they are settled.

## Proposed evaluation for Turn 8B

The concrete proposal is now in [live-run-plan.md](live-run-plan.md), which replaces the steps below.

**Not approved.** Every step needs the owner's go-ahead for models and spending first.

1. **Choose candidates without cost.** Read the public model list and record prices, limits, providers and parameters for about ten models from different developers, with the date. Check which model each one really is (see [approved models](#approved-models)). Exclude any whose reservation doesn't fit. The owner approves a shortlist.
2. **Prepare.** The owner creates the development key with a $1 limit at OpenRouter and sets it as a secret. Set a database budget of $0.25 for the first step.
3. **One tiny call** to the cheapest candidate with an invented case. Compare every recorded field and the cost with OpenRouter's own activity page. Stop on any difference.
4. **Probe each candidate** with one advocate and one judge prompt on the invented case: format, time, tokens, reasoning, truncation, reported provider and cost. At most two calls each, under a budget of $0.50.
5. **Set** the output limit and reasoning effort for each model and the shared timeout from the measurements. Replace a candidate that fails twice.
6. **One full trial in each version** with the official case, only after the owner confirms that the case text may be sent to the chosen providers.
7. **Report** all results, including failures, and the total spent. The owner then approves the seven models. Text quality is judged by the owner, and verdicts are never a selection criterion.

Stop at once if a cost differs from OpenRouter's record, if a substitute answers, or at $0.80 spent.
