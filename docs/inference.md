# Paid model calls

How the app will call real models through OpenRouter, what may be spent, and what happens when a call fails. Code: `openrouter.py`, `live.py`, `model_config.py`, `costs.py`, `budget.py`, `pipeline.py` and `execution.py` in `backend/app`. Covers FR-02, FR-08, FR-10, NFR-01 to NFR-03, AC-03, AC-09, AC-11, AC-18 and AC-27.

**Status: built and tested offline only.** No request has been sent to OpenRouter. The answers in the tests were written from its documentation, read on 28 December 2026. No real model is approved.

## The path of one call

```text
pipeline ── begin ──► StoreJournal ── maximum cost of this exact prompt ──► PostgreSQL
                                                                               │ covered by the trial and the budget?
                                                     no: nothing is sent ◄─────┤
                                                                               ▼ yes: attempt and reservation are saved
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
| Approved models in `backend/app/live_models.json` | The app refuses to start. **The file doesn't exist yet** |
| A budget in the database | Every paid trial is refused |

With real models, a request that sets `behavior` is refused, and public samples disappear.

## Approved models

Each entry holds the exact ID, name, status, the single approved provider, prices with the date they were checked, context and output limits, supported parameters and reasoning settings. A model can be used only if it is `approved`, priced, tied to a provider, supports strict JSON output and every setting we send, and has a bounded output. Otherwise the form shows it, disabled, with the reason. New entries start as `proposed`.

The entries in use are saved with each trial, so later price changes don't alter old records.

## What is sent

- One fixed address. Redirects and proxy settings of the machine are ignored, and no name, email or site address is included.
- The approved model and only its approved provider, without fallback. Providers that ignore a setting, keep prompts for training, or cost more than the approved price are excluded.
- The contract as a strict JSON schema, the output limit, and temperature and reasoning settings if the model has them.

If the answer names another model or provider, it is saved but not used. If it names none, the record says unknown.

## Costs

- **Estimated:** four bytes per token and half of the output limit. A guide for people.
- **Reserved, or maximum:** one token per byte, 500 tokens of overhead and the full output limit plus 50 tokens, at the highest rate that can apply. The trial counts two attempts for each role.
- **Actual:** only what the provider reports. Missing means unknown, never zero.

Reasoning tokens are part of the output tokens. They are recorded but never added a second time. All amounts are exact decimals, rounded up.

### Worked examples

These use the real case (sizes only) and the **invented** prices of the synthetic list, with a 2,000-token output limit. They say nothing about real models.

One advocate, `model-4`, at $0.30 per million tokens read and $1.20 written. The prompt and schema take 9,557 bytes:

| | Read | Written | Cost |
|---|---|---|---|
| Estimate | 9,557 ÷ 4 = 2,390 tokens → $0.000717 | 1,000 tokens → $0.0012 | **$0.001917** |
| Maximum of one attempt | 9,557 + 3,000 (retry feedback) + 500 = 13,057 → $0.0039171 | 2,050 → $0.00246 | **$0.0063771** |

Whole trials:

| | Models | Estimated | Reserved at the start |
|---|---|---|---|
| Version 1 | `model-4` seven times | $0.0171 | $0.1546 |
| Version 2 | `model-1` to `model-7`, $0.10/$0.40 to $0.80/$3.20 | $0.0239 | $0.2412 |

If the Version 1 trial then really costs $0.017, the other $0.1376 is free again when it ends. If one advocate call timed out, that call keeps counting at its own maximum until its cost is known.

**The reservation is about ten times the estimate.** For one model playing all roles, it is roughly 0.40 × the price per million tokens read plus 0.029 × the price per million written. At $3 and $15, that is about $1.63: such a model could never start under the $1 development budget, although a trial would probably cost about $0.19. Turn 8B has to choose models with this in mind.

## The budget

PostgreSQL decides, in triggers on `trials` and `model_calls`, so no code path can skip it. The rules hold for simultaneous requests because each decision holds one lock until it is saved.

1. **Starting a trial** needs its whole maximum: committed amounts plus this reservation must fit the limit. Each reviewer also has a number of paid trials in 24 hours.
2. **Every attempt**, including a retry, is checked again with its real prompt: the trial's charges plus this maximum must fit its reservation, and the budget must still hold.
3. **What counts** for a running trial is its reservation, or its charges if they are higher. For an ended trial it is its charges. A call of unknown cost is charged at its maximum.
4. **A later correction** replaces the unknown or earlier cost. Repeating it changes nothing.
5. **Anything unclear refuses:** no budget set, a call without a maximum, or an unreachable database.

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

**Limits on the provider's key are still needed.** The app only knows the calls in its own database. The $1 development key and the $3 hosted key should each have a hard limit at OpenRouter, which also covers other databases, other programs and a leaked key. The last $1 gets no key.

## When a call fails

Each role gets at most one retry, with the same model and the whole original prompt. A reply that breaks the format also gets our list of problems.

| Recorded as | Cause | Retry |
|---|---|---|
| `invalid_json`, `invalid_output` | Not JSON, or JSON that breaks the contract | Yes, at once, with feedback |
| `rate_limited` | 429, or credit held by running calls | Yes, after the requested wait, or 15 seconds |
| `provider_unavailable` | 502, 503, 529, no connection, or such an error inside an answer | Yes, after the requested wait, or 2 seconds |
| `truncated` | The output limit was reached before the answer was complete | No: the same limit would cut it off again |
| `authentication_failed`, `insufficient_credits`, `request_rejected`, `content_refused` | Needs a person | No |
| `wrong_model`, `wrong_provider`, `model_error` | A substitute, or an unknown form | No |
| `uncertain` | Timeout, lost connection, unreadable answer, 408, 500, 504, 524 | **Never** |
| A failed save | PostgreSQL | Only the save is repeated |

- A requested wait of more than 60 seconds ends the role instead of being shortened. Up to 5 random seconds are added, so roles don't return together. `X-Should-Retry: false` is obeyed.
- A failed call can have been charged. Its usage and cost are saved with it, and the budget counts them.

### Time limits

| Limit | Value | Reason |
|---|---|---|
| One call | 90 seconds, provisional | To be measured in Turn 8B |
| Whole trial | 540 seconds | Two stages of two calls and one wait take at most 2 × (90 + 65 + 90) = 490 seconds, which leaves 50 for saving |

No call is sent that could still be running at the deadline. A trial that runs out of time keeps its results and fails as `deadline_passed`, or as `role_failed` if a retry no longer fitted.

- **Reconciliation** counts from the last saved step, not from the deadline. All roles may be waiting for a retry, so it now leaves a trial alone for the longest wait (65 seconds) plus one minute, or the call timeout plus one minute.
- **Claims** are held for the whole trial, as before.
- **Shutdown** gives trials 20 seconds, so a deployment can cut off a 90-second call. It becomes `uncertain`, isn't repeated, and keeps its reservation. Avoid deploying during a paid trial.

## What only a real call can show

- Whether each provider accepts our JSON schemas in strict mode, for example `minItems`.
- Whether answers name the provider and model as documented, and how the price limits must be written.
- Real latency, token counts, and how close the estimates are.
- Whether refused requests are free. Until then they count at their maximum, so many refusals can use up the budget until they are settled.

## Proposed evaluation for Turn 8B

**Not approved.** Every step needs the owner's go-ahead for models and spending first.

1. **Choose candidates without cost.** Read the public model list and record prices, limits, providers and parameters for about ten models from different developers, with the date. Exclude any whose maximum doesn't fit. The owner approves a shortlist.
2. **Prepare.** The owner creates the development key with a $1 limit at OpenRouter and sets it as a secret. Set a database budget of $0.25 for the first step.
3. **One tiny call** to the cheapest candidate with an invented case. Compare every recorded field and the cost with OpenRouter's own activity page. Stop on any difference.
4. **Probe each candidate** with one advocate and one judge prompt on the invented case: format, time, tokens, reasoning, truncation, reported provider and cost. At most two calls each, under a budget of $0.50.
5. **Set** the output limit and reasoning effort for each model and the shared timeout from the measurements. Replace a candidate that fails twice.
6. **One full trial in each version** with the official case, only after the owner confirms that the case text may be sent to the chosen providers.
7. **Report** all results, including failures, and the total spent. The owner then approves the seven models. Text quality is judged by the owner, and verdicts are never a selection criterion.

Stop at once if a cost differs from OpenRouter's record, if a substitute answers, or at $0.80 spent.
