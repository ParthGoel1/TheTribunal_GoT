# Live run plan (Turn 8B)

**Proposed on 28 December 2026. The owner approved the models, providers and provisional settings, and up to $0.80 on invented material only. The official case was approved later, for one trial of each version. All four steps are done; see the [first results](verification.md#live-results) and the [official case](verification.md#official-case-results).** Prices and capabilities come from OpenRouter's public [model](https://openrouter.ai/api/v1/models) and endpoint lists, read on 28 December 2026 at 13:10 UTC. How paid calls work: [inference.md](inference.md).

## Proposed models

Version 1 uses `openai/gpt-oss-120b` for all seven roles. Version 2:

| Role | Model | Canonical name | Only provider (slug, name in answers) | $ per million, read / written | Reasoning | Output limit |
|---|---|---|---|---|---|---|
| Jon Snow | `openai/gpt-6-luna` **(replacement)** | `openai/gpt-6-luna-20260922` | `openai`, OpenAI | 0.10 / 0.50, cache write 0.125 | `none` | 2,000 |
| Tyrion Lannister | `qwen/qwen3-235b-a22b-2507` | `qwen/qwen3-235b-a22b-07-25` | `parasail/fp8`, Parasail | 0.14 / 0.80 | Has none | 2,000 |
| Daenerys Targaryen | `google/gemini-3.1-flash-lite` | `google/gemini-3.1-flash-lite-20260507` | `google-vertex/global`, Google | 0.25 / 1.50 | `minimal` | 2,000 |
| Grey Worm | `mistralai/mistral-small-3.2-24b-instruct` | `mistralai/mistral-small-3.2-24b-instruct-2506` | `parasail/bf16`, Parasail | 0.09 / 0.30 | Has none | 2,000 |
| Judge A | `openai/gpt-oss-120b` **(replacement)** | The same | `deepinfra/bf16`, DeepInfra | 0.037 / 0.17 | `low` (can't be off) | 3,000 |
| Judge B | `deepseek/deepseek-v4-flash` | `deepseek/deepseek-v4-flash-20260423` | `parasail/fp8`, Parasail | 0.14 / 0.28 | `none` | 2,000 |
| Judge C | `google/gemini-3-flash-preview` | `google/gemini-3-flash-preview-20251217` | `google-vertex/global`, Google | 0.50 / 3.00 | `low` | 3,000 |

Temperature stays 0.7, except for `gpt-6-luna`, which has no such setting. The timeout stays 90 seconds.

- **All seven** list `max_tokens`, `response_format` and `structured_outputs` for the chosen provider, and hold the prompts many times over. A local copy of the registry accepts them, and both configurations pass the server's checks.
- **Seven different models:** each has its own canonical name. The open ones have separate model cards. `gpt-6-luna` and `gpt-oss-120b` share a developer, as do the two Gemini models.
- **Data:** none of the seven endpoints trains on our text, according to OpenRouter's [list](https://openrouter.ai/api/v1/endpoints/zdr). Four promise zero retention: DeepInfra and the three at Parasail. OpenAI and Google Vertex are marked "safety retention" and may keep text to prevent abuse ([evidence](verification.md#zero-data-retention-results)).
- **Reasoning must be set for `deepseek-v4-flash`.** Left out, it defaults to `high`, which could use up the whole output limit.
- **Why Parasail:** DeepInfra also offers slower `flex` endpoints for these models. OpenRouter may choose them by itself for open models, and our request doesn't exclude them. Parasail has none for these three models.

### Why two models are replaced

- **`openai/gpt-5-mini` is incompatible.** OpenAI [retired it on 11 December 2026](https://developers.openai.com/api/docs/deprecations); only Azure still serves it on OpenRouter.
  1. Azure lists `max_completion_tokens`, not `max_tokens`. Our registry marks such a model `incompatible`, and our request requires every parameter.
  2. Microsoft [lists `minItems` and `maxItems` as unsupported](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/structured-outputs) in structured outputs. Both our schemas use `minItems`.
- **`openai/gpt-4.1-mini` works today but is retired on 14 January 2027.** Later trials and reruns would fail. OpenAI names `gpt-6-luna` as its successor. Its OpenAI endpoint was up only 71% of the preceding day, but 100% in the last half hour. Google Vertex was considered instead and not chosen ([evidence](verification.md#offline-preparation)).

`gemini-3.1-flash-lite` is retired on 7 May 2027. `gemini-3-flash-preview` is a preview without an announced end, so it may change or disappear.

### Documented, or still to be seen

| Documented | Needs a real call |
|---|---|
| IDs, prices, limits, listed parameters | Whether each provider accepts our two exact schemas |
| OpenAI and Google support `minItems` and `maxItems` | The same for Parasail and DeepInfra, which only list structured outputs |
| Reasoning counts within the output limit "on most providers" | Whether it does for these, and whether 3,000 tokens are enough |
| Answers name a model and a provider | Which exact names, and so whether a trial is `verified` |
| The listed retention policies | Whether `data_collection: deny` leaves each endpoint available |
| | Time per call against 90 seconds, token counts and real cost |

## Costs

Calculated with `costs.py` and the real case, on this computer only. "Reserved" covers two attempts per role and is a cautious calculation, not a guarantee.

| Role | Version 1 estimated | Version 1 reserved | Version 2 estimated | Version 2 reserved |
|---|---|---|---|---|
| Jon Snow | $0.000343 | $0.002003 | $0.000739 | $0.005314 |
| Tyrion Lannister | $0.000345 | $0.002012 | $0.001139 | $0.006968 |
| Daenerys Targaryen | $0.000344 | $0.002007 | $0.002101 | $0.012704 |
| Grey Worm | $0.000342 | $0.001988 | $0.000511 | $0.003544 |
| Judge A | $0.000568 | $0.005871 | $0.000494 | $0.004687 |
| Judge B | $0.000569 | $0.005878 | $0.001187 | $0.014984 |
| Judge C | $0.000568 | $0.005874 | $0.007733 | $0.067663 |
| **Trial** | **$0.003078** | **$0.025632** | **$0.013903** | **$0.115864** |

| Question | Answer |
|---|---|
| Can each start under $1? | Yes. Both together reserve $0.1415 |
| Do both fit $0.80? | Yes. The whole sequence below is estimated at $0.03 and reserves about $0.19 |
| Five trials of each version, hosted, under $3 | About $0.085 estimated; $0.71 if every reservation were used up |

The models as first proposed would also have fitted: $0.0297 estimated and $0.2095 reserved for Version 1, $0.0198 and $0.1597 for Version 2. Cost was not the reason for replacing them.

## Before the first paid call

| Missing | Who |
|---|---|
| Approval of the models, providers, settings and spending | Owner |
| `backend/app/live_models.json` with these entries. Until it exists, live mode doesn't start | Agent, after approval |
| A small tool for one call with the invented case, using the existing client. The app itself can only run whole trials | Agent, after approval, with offline tests |
| The key | Owner |
| Confirmation that the case text may be sent to OpenRouter and these providers (trials only) | Owner |

### Database

A database of its own keeps live records and the budget apart from others. The app never migrates by itself. All seven migrations and the budget commands were tried on an empty, disposable database.

```bash
docker run --detach --name tribunal-live-dev --publish 127.0.0.1:55433:5432 --env POSTGRES_USER=tribunal --env POSTGRES_PASSWORD=local-only --volume tribunal-live-dev:/var/lib/postgresql/data postgres:17-alpine
```

Run the rest from `backend/`, in one terminal:

```bash
export TRIBUNAL_DATABASE_URL=postgresql://tribunal:local-only@127.0.0.1:55433/tribunal
```

```bash
uv run alembic upgrade head
```

```bash
uv run python -m app.manage_budget set 0.20 --daily-trials 5 --note "Turn 8B development"
```

```bash
uv run python -m app.manage_reviewers add "Live development"
```

$0.20 covers one trial of each version and little more. `set 0 --note "Stop"` prevents every further call.

### Key

The owner does this, in the macOS Terminal app rather than a terminal inside a coding assistant, which may be able to read it.

1. At https://openrouter.ai/settings/keys, create a key only for this, with a **credit limit of $1 that never resets**. **This doesn't apply to the key in use:** the course instructor supplied it with a $5 limit, and its account settings aren't the owner's to change. Our own ceiling of $0.80 is the only guard. Switch automatic top-up off. This limit also covers whatever our own budget can't see.
2. Save it in the macOS keychain. The command asks for the key without showing it, so it stays out of the shell history:

```bash
security add-generic-password -U -a "$USER" -s tribunal-openrouter-dev -w
```

3. Start the app from `backend/`, in the terminal with the database setting. The key exists only in this process:

```bash
OPENROUTER_API_KEY="$(security find-generic-password -a "$USER" -s tribunal-openrouter-dev -w)" TRIBUNAL_LIVE_INFERENCE=enabled TRIBUNAL_ASSET_DIR=../private-assets/trb-js-001 uv run uvicorn app.main:app --port 8000
```

Never paste the key into a chat, a file in this repository or a command. The keychain protects it from Git and logs, but programs running as the same user can still ask for it. Disable the key at OpenRouter when the runs are done, or at once if it may have leaked.

## Sequence

| Step | Calls | Estimated | Reserved | Continue only if |
|---|---|---|---|---|
| 1. Judge prompt of the invented case to `gpt-oss-120b` | 1 | $0.0004 | $0.0021 | Valid output, expected names, and the same cost as on OpenRouter's activity page |
| 2. One prompt of the invented case to each of the other six models, in its Version 2 role | 6 | $0.0115 | $0.048 | Each is valid, complete and under 90 seconds |
| 3. One Version 1 trial, official case | 7 | $0.0031 | $0.0256 | Completed, with every cost known |
| 4. One Version 2 trial, official case | 7 | $0.0139 | $0.1159 | The same |

Steps 1 and 2 have no automatic retry, and their calls aren't in the database, so only the key's limit covers them. Calls in steps 3 and 4 get at most one retry.

**Stop** if a cost differs from OpenRouter's record, if another model or provider answers, or at $0.80 spent. If a model fails, the owner decides what happens next. A verdict is never a reason to change a model.
