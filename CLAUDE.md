# CLAUDE.md — Tribunal agent context

## Mission and authority

Build the Tribunal for Parth Goel's Agentic Software Engineering course. Claude Code is permitted per the owner. **Read [spec.md](spec.md) before editing; it owns product behavior, requirements, customer decisions and acceptance criteria.** This file governs implementation. Read only relevant existing code and audit entries for the active task.

Parth is the engineer and approves product/architecture changes, model selection, spending, deployment/publication and risky actions. You own routine implementation details within an approved task (functions, module organization, local refactoring, tests). Do not invent ambiguous requirements; propose the smallest defensible decision and explain trade-offs. Never weaken an acceptance criterion silently.

## Build-turn discipline

A build turn is one bounded, authorized coding task starting from a committed Git checkpoint, with implementation, verification and a handoff. The course requires a commit before every agent run; apply this conservatively to each new authorized coding run, and seek clarification if the course defines a stricter boundary.

1. Inspect Git status/log; ensure a genuine pre-run commit. Preserve user work; do not stash, reset or amend without approval.
2. Restate task, relevant FR/NFR/AC IDs, plan and exclusions. Ask only when a consequential decision is missing.
3. Implement the smallest complete, verifiable slice. Use TDD where appropriate.
4. Review diff, run relevant checks and practical regression suite; record observed outcomes.
5. Update the context state below and `docs/verification.md`; explain limitations and next action.
6. Make meaningful local commits within the authorized turn, ending with a clean tree (DEC-03). Then stop: the owner reviews and must approve the next turn. Do not push, amend published history, deploy, incur charges, publish restricted assets or perform destructive actions without approval.

Target roughly eight meaningful commits per working day by using small coherent slices; never create no-op, backdated or fabricated history to meet a quota. Test implementation and feature implementation may be separate meaningful commits when the evidence supports it.

## Testing and verification

- Use RED → GREEN → REFACTOR for software behavior (validators, orchestration, contracts, state transitions, persistence rules, authorization). Capture actual failing test for expected missing behavior, then actual passing tests and regression results. Don't weaken tests just to make them pass.
- Use deterministic fake model responses in default unit/integration tests, isolated PostgreSQL for real persistence checks, component/browser tests for interaction, and health/smoke/manual checks for deployment or docs. Do not manufacture a failing unit test for every non-code task.
- Exercise negative paths: invalid mode/output, independent prompts, injection-like advocate content, retries with feedback, historical recovery provenance, database-only retries and ambiguous commits, overlapping starts, owner scope, cost limits, failed state, replay without inference.
- Live tests require owner-approved budget and real OpenRouter calls. Never present fake responses as live. Do not assert a predetermined morally correct verdict.
- Engineer/designated reviewer assesses sampled AI output against spec's semantic checklist. End users exercise moral judgment, not mandatory quality evaluation.
- Report unavailable checks honestly; never claim a test, deployment, live run or review occurred unless observed.

## Implementation and safety

- Honor spec architecture (React + TypeScript, FastAPI, PostgreSQL, OpenRouter; one shared fixed workflow). Keep API handlers thin, contracts typed and model adapter injectable.
- Follow spec's exact role isolation, prompt/version snapshots, retry/recovery and human-authority rules. No hidden model substitution or unlabeled reuse. Treat all LLM-generated text as inert data; delimit it and separate it from trusted judge instructions.
- Persist attempt records before dispatch; never reissue a paid call solely because persistence failed. Use idempotent storage writes/transactions, preserve original outputs, and transparently mark uncertain failures.
- Tie record ownership to persistent reviewer identities, not sessions; store access codes only as secure hashes. Enforce ownership, atomic single-active-run policy, duplicate redirect only for same owner, configured budget and curated model IDs. Default tests must not spend real credit.
- Keep credentials server-side in environment/secret storage, use placeholder-only .env.example and .gitignore. In public files, refer to the course instructor/customer by role only. No keys in code, frontend, logs, snapshots or exports. Escape model text; parameterize database access; minimize personal data.
- Prefer readable cohesive functions and minimal dependencies. Don't add features beyond scope or frameworks without justification. Never stage `source-materials/`, `private-assets/` or text extracted from the course pack; tests use synthetic fixtures. External reference repositories are for engineering inspiration only: do not copy their implementation or adopt conflicting requirements. Never publish restricted course assets or email content without permission; record decisions in your own words.

## Audit artifacts

- `spec.md`: product source of truth; approved changes recorded with rationale.
- `docs/decisions.md`: date, decision ID, choice, alternatives, reason, approval/source, affected requirements.
- `docs/remediation-turn-7-5.md`: status, evidence and limits of each audit finding.
- `docs/verification.md`: append actual turn date/time, scope/IDs, pre-run commit hash, task prompt or faithful summary, changed paths, RED/GREEN/refactor or other verification commands and observed results, live/manual evidence, risks and review status. Link genuine result commits when available.
- `docs/design.md`: visual rules and foundations. Follow it for all interface work, and use tokens and `frontend/src/ui` components before adding styles.
- `README.md`: accurate current project status, actual setup/test instructions and live URL after verification. No invented facts.

## Build roadmap (approved 24 December 2026, DEC-01 and DEC-04; revised 28 December 2026, DEC-47)

| Turn | Scope | Frontend increment | Gate |
|---|---|---|---|
| 1 | Deployable skeleton, test harness, hosting research | App shell showing API health | Local container serves app and health endpoint |
| 2 | Case assets and immutable snapshots | Case briefing | AC-01, AC-22 (part) |
| 3 | Output contracts and model rules | Trial setup form and validation | AC-02, AC-03, AC-08 |
| 4 | Prompts and seven-role pipeline with a fake model | Results view on labelled fake data | AC-04, AC-06, AC-07, AC-10 (part) |
| 5 | PostgreSQL records, reviewer identities, start lock | Cost and provenance fields in results | AC-05, AC-11, AC-22 (part) |
| 6 | Retries, opted-in recovery, reconciliation | Failed, partial and recovered states | AC-09, AC-18, AC-23, AC-24 |
| 7 | Sessions, trial API, worker, history | Sign-in, start, progress and history wired to the API | AC-05, AC-12, AC-17, AC-26 |
| 7.5 | Reliability hardening after the audit, CI | None | Audit failures are regression tests |
| 8A | OpenRouter adapter, call records, budget guard and retry policy, offline only | Model choices and cost estimate | AC-27; no key needed |
| 8B | Model probes with the $1 key | None | Owner approves models, settings and spending first |
| 9 | Human judgment, trial page improvements | Your judgment | AC-15 |
| 10 | Hosting, database accounts, backups, sign-in limit, shutdown | None | AC-20 (storage part) |
| 11 | Comparison, exports, rerun (publication deferred, DEC-77) | The same | AC-13, AC-14, AC-16 |
| 11.1 | A busy model: limits, waits, messages, schedules | Waiting states, failure messages | The failed live trial is repeated offline |
| 12 | Submission audit, owner's evaluation (ten live trials were a target, DEC-94) | None | AC-19, AC-20, AC-21 |

Each turn needs its own approval. Details: section 15 of `docs/audit-turn-7.md`.

Scaffold the deployable app early (before all features are done); validate each slice locally and the finished application in its actual hosted environment. Split slices into smaller turns with meaningful tests and commits. Do not spend all the time on foundations before proving the workflow.

## Current state — update each turn

- **Baseline:** Git initialized on `main` on 24 December 2026; the baseline commit holds planning documents only. The initial planning run happened before the repository existed (see `docs/verification.md`).
- **Decisions:** `docs/decisions.md` lists the approval status of each one. Record new ones as proposed until the owner approves them.
- **Turn 1 accepted:** `backend/` (FastAPI, `GET /api/health`, single-origin static serving), `frontend/` (design tokens, base components, and a React shell with loading, healthy and error states), `Dockerfile`, `scripts/smoke_container.sh`.
- **Turn 2 accepted:** `backend/app/case_assets.py` (verified loading), `snapshots.py`, `case_api.py` (`GET /api/case`), `roles.py`, `backend/tools/extract_case.py`, and the briefing in `frontend/src/case`. Real assets live in the ignored `private-assets/trb-js-001`; tests use `backend/tests/synthetic_case.py`.
- **Turn 3 accepted:** `backend/app/contracts.py` (output contracts; see `docs/contracts.md`), `issues.py`, `model_config.py`, `models.json` (synthetic list), `model_api.py` (`GET /api/models`, `POST /api/configuration-checks`), and the setup form in `frontend/src/setup`. Both validators run `frontend/src/setup/configuration-cases.json`; change the rules in both.
- **Turn 4 accepted:** `backend/app/prompts.py` (pure prompt builders), `pipeline.py` (`run_trial`, `ModelClient`, `Settings`, `TrialResult`), `snapshot_trial` in `snapshots.py`, `sample.py` and `sample_api.py` (`POST /api/sample-trials`, fake model, synthetic list only), and `frontend/src/results`.
- **Turn 5 accepted:** `backend/app/migrations` (schema, constraints, triggers), `database.py` (`connect`, `upgrade`, `storage_status`), `store.py` (`TrialStore`), `storage_api.py` (`GET /api/storage`), `frontend/src/StorageStatus.tsx`. See `docs/database.md`. Backend tests need Docker.
- **Turn 6 accepted:** `backend/app/journal.py` (result types, `Journal`, `MemoryJournal`), `pipeline.py` (`conduct_trial`, one retry, unknown outcomes never repeated), `execution.py` (`run_stored_trial`, `StoreJournal`), `reconciliation.py` (at startup and every 30 seconds), migration `0002`, `store.py` additions (`record_reply`, `recover_argument`, `claim`, `reconcile_trial`, `comparable_trials`), sample scenarios, and `TrialView.tsx` and `wording.ts` in `frontend/src/results`. Code that runs trials must use `app.state.store`, because it knows which trials this process runs.
- **Turn 7 accepted:** `backend/app/access.py`, `session_api.py`, `trial_api.py`, `http_rules.py`, `worker.py` (`TrialRunner`), `manage_reviewers.py`, migration `0003`, and `api.ts`, `router.tsx`, `session/` and `trials/` in `frontend/src`. See `docs/api.md`. New private endpoints must use the `reviewer_gate`; public ones must be added to the list in `test_session_api.py`. All trials use the fake model.
- **Audit accepted:** `docs/audit-turn-7.md` is a historical record; don't edit it. Track findings in `docs/remediation-turn-7-5.md`.
- **Turn 7.5 accepted:** cleaned call details (`CallDetails` in `journal.py`), time limits (`database.py`), waiting before settling (`reconcile_trial`), a loop that survives errors, migration `0004` with `call_addenda` and `call_costs`, and `.github/workflows/ci.yml`. To total costs, use `latest_cost_usd` from `call_costs`. Keep `SAVE_SECONDS` below `SETTLE_MARGIN`.
- **Turn 8A accepted, offline behavior only:** `backend/app/openrouter.py` (the only code that can reach a provider), `live.py` (the switch), `costs.py`, `budget.py`, `manage_budget.py`, migration `0005`, `POST /api/trial-estimates`, and `CostEstimate.tsx` and `CallDetails.tsx` in `frontend/src`. See `docs/inference.md`. The budget is enforced by PostgreSQL triggers; never work around them. A cost nobody reported is unknown, never zero. Real models would go in `backend/app/live_models.json`, which must not exist before the owner approves them.
- **Turn 8A.1 accepted, offline behavior only:** R8A-01 to R8A-09 are fixed, with migrations `0006` and `0007` ([evidence](docs/verification.md)). DEC-53 to DEC-61 are approved as revised. Merged into `main` at `d797b52`. Rules: accept new results only through `check_response`; await nothing between the second deadline check and the call; never use another isolation level than `READ COMMITTED` for paid records; decide who answered only with `check_identity`; call a reservation "reserved", never "maximum".
- **Unverified:** real timeouts, refusals, cut-off answers and content failures; only one real failure (HTTP 429, retried) has been seen. The quality of the arguments is the owner's to judge. Never describe offline tests as provider evidence.
- **Turn 8B and DEC-62 accepted for technical execution, model compatibility, accounting, persistence and replay** (merge `31d4d00`). Weak arguments are accepted as limits of the models that need human evaluation, not another inference turn. All seven models of DEC-62 passed, alone and in one Version 2 trial, and one trial of each version with the official case completed ([evidence](docs/verification.md)). Spent $0.0226 of the $0.80 ceiling, or $0.0239 with one call of unknown cost. `backend/tools/probe_model.py` makes one call and counts it in `docs/live-probes.jsonl`; never edit that file by hand. The budget of the local database `tribunal-live-dev` is 0; when raising it, leave room for the probes. **The official case may be sent only for the trials the owner approves,** and both approved ones have been used; anything more needs a new confirmation. Never put official text, prompts, model answers or trial records into Git. Use the key only as an environment variable filled from the keychain; never print it. The course instructor supplied it for this project, with a $5 limit. The owner doesn't control its account, so never try to change its settings or ask for another key. Our own ceiling of $0.80, including everything already spent, is the only guard.
- **Turn 9 and DEC-63 to DEC-68 accepted** (merge `ee02c3a`): `save_judgment` in `store.py`, migration `0008`, `PUT /api/trials/{id}/human-judgment`, `GET /api/trials/{id}/case`, `default_assignments` in the registry, and a rebuilt interface (`Drawer`, `Reader` and `SectionNav` in `frontend/src/ui`, `YourJudgment.tsx` in `trials/`). Never record a judgment for the owner; test with a separate reviewer in a disposable database. `tribunal-live-dev` was backed up and is at `0008`.
- **Turn 10 accepted.** The site has its database and the official case. **Live inference is on, with $0.50 approved in total;** the owner's trial of each version completed and was verified, for $0.0093. Every trial started there now costs money, so the agent must not start any. The hosted checks are done except a real cold start (see `docs/verification.md`). Don't deploy during a live trial. Test on the hosted site only with temporary reviewers, and revoke them afterwards: their trials can't be deleted. Code: `backend/app/database_access.py` (the limited account `tribunal_app` and its `RIGHTS`; every new table needs an entry), `backend/tools/hosted.py` (the only way to manage the hosted database), `client_address` in `session_api.py`, `ProtectiveHeaders` in `http_rules.py`, and `case-bundle.json` in `case_assets.py`. DEC-69 to DEC-71 are the owner's decisions; DEC-72 to DEC-75 are approved. Follow `docs/hosting.md`. Never print, ask for or paste a database address, access code or key. Never raise the hosted budget above the approved $0.50 without the owner's approval of an amount.
- **Turn 11 accepted** (merge `f48bd9f`): `backend/app/exports.py` (two JSON files; amounts are text, reasoning is part of output), `reruns.py` (`rerun_obstacles`), four endpoints in `trial_api.py`, `clean_experiments` in `store.py`, and `compare/`, `AfterTrial.tsx` and `RerunDialog.tsx` in `frontend/src`. No migration. Rules: a rerun takes its setup only from the original and is refused if anything differs; an export never contains the case text, provider references, the reviewer or the human judgment; a comparison never names a winner. DEC-78 to DEC-82 are approved; DEC-86 revises DEC-80. The owner deferred publication (FR-20, AC-25; DEC-77): don't build it or claim it. Merging deploys the site, so it needs the owner's approval. No rerun with real models has been tried.
- **Turn 11.1 deployed, first part:** limits for single models (`max_concurrent_calls` in `live_models.json`, `_Schedule` in `pipeline.py`), a 30-second wait after a 429, `rate_limit_reason`, messages in `wording.ts`, and migration `0009`. Rules: `SCHEDULING` in `snapshots.py` and `snapshots_agree` in PostgreSQL must list the same settings; put a new setting there only if it can't change what anyone is asked; never store a provider's own text about a limit. Hosted database: at `0009` since 29 December 2026; the way back is in `docs/hosting.md`. Never add a field to a saved model entry: the app of Turn 11 couldn't show that trial after a rollback. DEC-83 to DEC-88 are approved.
- **Turn 11.1, second part, accepted and deployed:** a private `background.json` beside the case files (`load_background`), names and sentences of models in `frontend/src/model-wording.json`, `PlannedCost.tsx`, and `formatCost` for summaries with `formatExactCost` for details. Rules: the background never enters the case, a prompt, a snapshot or a trial's own case, and its text never enters Git; every approved model needs an entry in `model-wording.json`. DEC-89 to DEC-92 are approved. **The owner deferred both changes to the judges' output (DEC-93): don't change their prompts or formats.** `docs/assessment-judge-output.md` has the reasons and a limitation the owner found.
- **Turn 12: the submission audit is in `docs/submission-audit.md`. Features are frozen, and no further paid calls are made (DEC-94). The one exception, a Version 1 trial by the owner, has been used (DEC-95).** Only corrections of real defects are allowed. **Final deadline: 29 December 2026, 23:55 IST.**
- **Private trial records:** the only originals are in the Docker volume `tribunal-live-dev`. Never delete or change it. Tested backups from Turn 8B and from before `0008` are in a private folder outside the repository; never publish or delete them.
- **Owner only:** `docs/owner-review.md` holds the owner's own review notes. Never create, write or edit it, and never describe agent checks as human review.
- **Open:** whether to send `zdr: true` (three of the seven endpoints may keep text), asset redistribution permission. The owner decided to host the official case behind sign-in for the course evaluation (DEC-71). The course instructor hasn't explicitly confirmed it, so never claim that. It stays out of Git, the image and every public page.
- **Pending checks:** a real screen reader; Safari and Firefox; a cold start of the hosted site.
- **Last verified gate:** Turn 11.1 at `fbcd829` (merged as `3fdc514`): 1,553 backend and 379 frontend tests, the container test and GitHub Actions. On the hosted site only pages without sign-in were checked. See `docs/verification.md`.
- **Live preview:** https://tribunal-6rzy.onrender.com, verified 29 December 2026 at `3fdc514`, with its database, the official case behind sign-in, and live inference on. Its database expires on 27 January 2027. Render may redeploy when `main` is pushed, so treat every push as a possible deployment.
