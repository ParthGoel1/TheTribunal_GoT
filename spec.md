# Tribunal — Product and Engineering Specification

**Status:** Customer-approved core scope; revised engineering baseline (owner feedback)  
**Owner:** Parth Goel  
**Case:** TRB-JS-001 — Jon Snow  
**Baseline date:** 24 December 2026  
**Final submission:** 29 December 2026, 23:55 IST (revised deadline, course Session 9, slide 25, as reported by the owner).

This document is the product source of truth. [CLAUDE.md](CLAUDE.md) governs how the coding agent works. A requirement is not complete until its acceptance criteria are verified. Changes to approved scope require an explicit owner decision and a recorded rationale.

## 1. Intent

Build a deployed, full-stack cognified application that examines whether Jon Snow was justified in killing Daenerys Targaryen, considering what he knew and could reasonably expect at the time. Four independent advocates present competing arguments; three independent judges apply distinct moral and political principles. The system presents their judgments separately so the human can make an accountable decision.

The application also enables comparison of one-model and seven-model arrangements, including their arguments, verdicts, time, cost and reliability. It is not a court of law, a general-purpose debate chatbot, or an automated source of moral truth.

## 2. Sources and customer decisions

Authoritative product materials, in descending order for conflicts:
1. The course instructor/customer's written clarification approving both modes, the stack, and stored runs; his subsequent permission to use Claude Code is reported by the project owner.
2. Updated **The Tribunal: the Jon Snow case asset pack** (received 24 December 2026), including its explicit two-version requirement.
3. Session 4 slides, especially slides 3–8, 19 and 21; course portal project rules; Session 3 on cognified systems and model economics.
4. This specification, which makes the remaining engineering decisions explicit.

Retain source/version references and the customer decisions in the repository's audit trail. Do not publish personal correspondence or course documents without authorization. The project owner must supply the official asset pack and authorize any public redistribution of its contents. The application needs accurate, versioned role and charge-sheet assets; do not silently reconstruct missing text from memory. If redistribution is not authorized, ask the owner for permitted assets or an appropriate private deployment-only input method and document how reviewers can obtain them.

### Customer-approved decisions

| Decision | Selected option | Alternative and trade-off |
|---|---|---|
| D-01 | Fixed Jon Snow case | Custom cases require input design, validation and new role profiles; not needed. |
| D-02 | Both a single-model and a seven-distinct-model arrangement; same roles, prompts and workflow | One arrangement is cheaper to implement but removes comparison. |
| D-03 | React + TypeScript, Python + FastAPI, PostgreSQL, OpenRouter | A single framework can simplify hosting; separation provides clear boundaries. |
| D-04 | Native Python orchestration | An orchestration framework adds complexity to a fixed, two-stage workflow without a corresponding need. |
| D-05 | Persistent trials, original-output replay, rerun and stored configuration/time/cost | Ephemeral execution is simpler but prevents meaningful comparison and inspection. |
| D-06 | Deploy an initial version early | Deferring deployment hides integration and infrastructure failures. Hosting choice belongs to the engineer. |
| D-07 | Development audit trail linking specification, context, agent work and verification, with a commit before each agent run | A final code snapshot alone cannot demonstrate engineering decisions or verification. |

The updated asset pack requires exactly seven distinct models in version 2, not merely optional per-role variation.

### Owner-approved decisions (24 December 2026)

Parth Goel approved these with the eight-turn plan. Rationale and alternatives are in [docs/decisions.md](docs/decisions.md).

| Decision | Approved position |
|---|---|
| DEC-02 | The course pack and text extracted from it stay out of the public repository until redistribution permission is confirmed. Assets are identified by SHA-256; automated tests use synthetic fixtures where appropriate. |
| DEC-04 | Persistence precedes paid inference; minimal frontend functionality is built alongside each backend component. |
| DEC-05 | Individual reviewer access codes map to persistent reviewer identities, which own records. Sessions authenticate; they do not define ownership. |
| DEC-06 | The owner may publish a completed trial through an explicit flag. Published records exclude human judgments and sensitive information. **Postponed by the owner on 29 December 2026 (DEC-77): not implemented.** |
| DEC-07 | Separate OpenRouter keys: $1 development, $3 hosted execution, $1 reserved. Actual, estimated and reserved cost are distinct. **Revised by DEC-70 on 28 December 2026:** one key supplied by the course instructor with a $5 limit; at most $0.80 for development and $3 for hosted trials, enforced by our own budget. |
| DEC-08 | One container serves the built React app and FastAPI from a single origin, with managed PostgreSQL. Provider is chosen after researching current options and prices. |
| DEC-09 | Official profiles stay verbatim. The shared prompt states the charge-sheet grounding and no-later-events rules; compliance is judged semantically. |
| DEC-10 | Seven distinct affordable models supporting the required structured outputs, no silent substitution, live inference only with explicit owner approval. |

### Engineering decisions for this baseline

- One codebase, two execution modes; no duplicated applications.
- Users review and submit the fixed charge sheet rather than author new cases.
- Approved, server-side model allowlist; the user chooses a single model or seven distinct model IDs, with sensible configured defaults.
- Explicit optional human verdict with optional reasoning, independently stored if the user chooses to save it. The course requires human authority but does not explicitly require persisting this choice.
- Trial comparison, downloadable protocol and call ledger, immutable snapshots of exact case/profile/prompt/schema/settings, strict validation and bounded retries.
- Approved authentication (DEC-05): an individual reviewer or owner access code is exchanged server-side for a secure session cookie. Each code maps to a persistent reviewer identity that owns its trials and judgments across sessions; codes are stored only in securely hashed form. Published read-only demos are public (postponed by DEC-77, so no real trial is public); history, judgments and live runs are authenticated and owner-scoped. Public display of the case text depends on redistribution permission (DEC-02). No registration/email/password recovery unless requested.

## 3. Scope

**Included:** charge sheet review, seven official roles, both model configurations, real OpenRouter execution, progress and error feedback, independent structured arguments and verdicts, history/replay/rerun/comparison, optional human verdict, cost and latency records, deployment, testing, audit trail.

**Excluded:** custom cases or profile editing, dynamic planning and tool selection, agents debating in multiple rounds, consensus or majority verdicts, web crawling/RAG/novel or interview evidence, silent model substitution, production-grade multi-tenancy, and unsupported claims about moral correctness.

## 4. Case and evidence rules

The official updated charge sheet and profiles are authoritative. Store them as immutable versioned application assets; preserve wording, evidence rules, prescribed output formats and philosophical questions. The case is moral and political, not modern criminal law.

- Four advocates: Jon Snow (defence), Tyrion Lannister (defence), Daenerys Targaryen (prosecution), Grey Worm (prosecution).
- Three judges: A — Duty and Right (Kant-inspired); B — Harm and Liberty (Mill-inspired); C — Power and Responsibility (Arendt-inspired). They apply the official profiles, not impersonations of the thinkers or claims about the thinkers' personal verdicts.
- Use only agreed facts and relevant HBO television-series events. Facts available to Jon at the decision are the basis of judgment; later events, novels, fan theories, interviews, modern criminal law and unsupported inventions are excluded.
- Clearly distinguish fact from counterfactual or prediction; alternatives and predicted consequences are uncertain. A profile's background does not override the no-hindsight rule.
- Do not treat advocacy claims as evidence unless supported by permitted material.
- The shared prompt states that each of an advocate's three required arguments must be grounded in the charge sheet, and that events after the killing cannot inform the judgment, even where a profile's background mentions them. Profiles are not edited to remove such mentions. Compliance is a semantic evaluation criterion (section 12), not something the structural validator can establish.
- The app cannot independently guarantee factual fidelity to the television series without verified material. Prompts enforce the rule, structural checks enforce shape, and human evaluation checks meaning. Do not claim automatic factual verification where none exists.

## 5. User journey and interface

### Screen A — Case briefing

Show the precise question, agreed facts, open questions, evidence boundaries, defence/prosecution profiles and judge frameworks. Provide readable expandable detail without hiding essential evidence. The user can proceed to trial setup after reviewing the fixed charge sheet.

### Screen B — Trial setup

Select version 1 or version 2, view/choose allowed model IDs, see that version 2 needs seven distinct models, and see any available cost estimate labeled as an estimate. Preview the configuration, estimated cost and optional historical-argument recovery policy, then start explicitly. Recovery defaults to off. Invalid configurations are visibly rejected before paid inference. Starting a trial must not happen on page load. If a run is already active for the user, reject duplicate start with HTTP 409 and return its trial ID so the UI navigates to it. A global busy response must not expose another user’s private trial.

### Screen C — Proceedings

Show a persistent trial ID, current stage, role status, elapsed time, completed advocate arguments, and meaningful errors. Acknowledge the request immediately and update progress regularly during inference. The user can leave and return to the same run. Judges cannot begin until all four valid arguments are present, either fresh or explicitly authorized historical recovery. A failed or partial run is never a completed result; a recovered run is visibly labeled separately from a fully fresh completed trial. No automatic repeated billing from page refresh.

### Screen D — Results and human judgment

Present the three verdicts beside each other with equal visual prominence, with principle, reasons, strongest objection and response, and verdict-flipping doubt. On narrow screens use an equally weighted stacked arrangement. Show advocates' complete structured arguments and the case material for inspection. Show model assignments, freshness/recovery provenance and cost/time metadata alongside the results.

After the three model judgments, offer a separate **Your judgment** section. The human may select JUSTIFIED, NOT JUSTIFIED or UNDECIDED and optionally write reasoning. Saving is optional; do not preselect or nudge a verdict. Do not compute a majority, rank judge verdicts as correct, synthesize a consensus, or grade the human. A saved human judgment is clearly labeled as such and does not modify the AI verdicts.

### Screen E — History and comparison

List stored trials, statuses, freshness/recovery markers, timestamps, mode, duration and cost (with missing values explicitly labeled). Reopen original outputs without inference, rerun configuration only upon explicit confirmation, and compare two completed trials across role assignments, separate verdicts, arguments and economics. Label nonidentical prompt/config versions, incomplete cost or incompatible settings; differences are not proof of model superiority. This is a system-level comparison: judge inputs may change because advocates change, and stochastic outputs vary; no individual model causal effect is claimed. Recovered trials are excluded from default fresh-run comparisons and may be inspected separately. Show empty, loading and failure states.

### Design direction

An original, restrained tribunal/courtroom-inspired visual identity with clear typography, accessible contrast and consistent navigation. Avoid unlicensed promotional imagery, decorative clutter, fake statistics and controls with no behavior. User flow, information hierarchy, interaction and feedback are more important than ornamental polish.

## 6. Functional requirements

| ID | Requirement |
|---|---|
| FR-01 | Load and display the exact fixed, versioned case and seven official profiles. An optional private introduction for readers may stand beside them, marked as no evidence and kept out of the case, prompts and snapshots (DEC-89). |
| FR-02 | Validate version 1: all seven roles use one assigned model. |
| FR-03 | Validate version 2: all seven roles use seven distinct approved model IDs. |
| FR-04 | Create a durable owner-scoped trial with a unique ID, immutable snapshot reference, actual mode, model configuration, timestamps and initial status before starting inference. |
| FR-05 | Execute four advocates independently with identical charge-sheet content, their own profile and the advocate output format. |
| FR-06 | Only after all four validated arguments are available (fresh or explicitly authorized compatible historical recovery), execute each judge independently with the same charge sheet, four arguments, own profile and judge output format. |
| FR-07 | Enforce structured output contracts deterministically; malformed or incomplete outputs must not be accepted as valid. |
| FR-08 | Track trial and participant states, timeouts, failures, bounded retries and explicitly opted-in historical advocate recovery without fabricating fresh results. |
| FR-09 | Persist original accepted arguments and judgments, independently and without a summary/merged verdict. |
| FR-10 | Record each actual model request attempt, requested/returned model identity when available, timestamps, latency, usage, cost and outcome. |
| FR-11 | Display protocol, side-by-side independent verdicts, and execution economics; clearly identify partial/failed/recovered runs. |
| FR-12 | Replay historical records without invoking OpenRouter or changing stored AI outputs. |
| FR-13 | Rerun a historical configuration as a new trial after explicit confirmation, using the original immutable snapshot; disclose/block unavailable historical models/configurations rather than silently substitute. **Narrowed by DEC-80:** the rerun is refused if the current case, prompts, output format or model settings differ from that snapshot. A different schedule of calls is disclosed and allowed (DEC-86). |
| FR-14 | Compare two completed fresh trials role-by-role by default (recovered trials may be inspected separately), showing config, separate verdicts, time, cost and comparability limitations. |
| FR-15 | Allow an optional independent human verdict and optional reasoning; keep it distinct from model outputs. |
| FR-16 | Export a trial protocol and model-call/budget ledger as machine-readable JSON without secrets or private session data. |
| FR-17 | Deploy a usable public web application with protected inference endpoints and demonstrable real model execution. |
| FR-18 | Save content-addressed immutable snapshots sufficient to reconstruct exact historical role definitions, templates, schema and requested settings. |
| FR-19 | Authenticate operations through sessions bound to persistent reviewer identities, protect private records, and atomically reject overlapping starts; redirect the same owner to their active trial. |
| FR-20 | Let the project owner publish or unpublish a completed trial as a read-only public demo that excludes human judgments, reviewer identities and other sensitive information. **Deferred by the owner (DEC-77): not implemented.** |

All requirements except FR-20 remain in scope for the revised timeline. On 29 December 2026 the owner deferred FR-20 and AC-25 (DEC-77). Their wording is kept, because they are postponed, not withdrawn. Build the core (FR-01–12, FR-17–19) before secondary UX/comparison/export polish; FR-13–16 remain planned deliverables, not discarded requirements. Build minimal frontend functionality alongside each backend component (DEC-04).

### Model selection and experimental controls

- Stable role IDs: jon_snow, tyrion_lannister, daenerys_targaryen, grey_worm, judge_a, judge_b, judge_c.
- Version 1: exactly these seven role assignments and exactly one distinct approved model ID.
- Version 2: exactly these seven role assignments and exactly seven distinct approved model IDs. Use a curated allowlist of verified distinct underlying model IDs; do not attempt arbitrary alias resolution. Pin the approved IDs and pricing metadata in configuration, version the allowlist, and reject unsupported IDs. Select models using the owner-approved $5 budget, measured structured-output competence and current provider availability.
- Role profiles, charge sheet, templates, workflow and output schemas must be identical across modes. Do not append the mode name or model identity to role prompts unnecessarily.
- Use separate stateless requests. Never concatenate the seven roles into a shared conversation.
- Keep generation settings consistent where supported, record requested settings and disclose differences in model capabilities. Do not silently switch models when a request fails.
- A single trial uses seven successful logical role invocations; retries may increase actual calls and costs.
- Outputs are stochastic; replay is exact retrieval, while rerun is a new experiment. Repeated runs are necessary to assess variability. Compare the two configurations at system level (not a controlled causal study of individual models). A target of ten total live trials, approximately five per mode if funds and reliability permit, is a planning target rather than a guaranteed quota.

## 7. Output contracts

Use typed schemas in the backend and corresponding frontend data contracts. Field names below define semantics; the exact official instructions and profiles must be preserved. JSON output is an implementation transport, not a change to the required content.

### Advocate result

- position: one sentence stating whether the killing was justified and why.
- arguments: exactly three items, each with point and supporting evidence from the charge sheet.
- strongest_counterargument: statement and response.
- doubt: one uncertainty or counterfactual that could change the outcome.
- closing: nonempty, at most 120 words.
- Role identity is assigned by trusted server metadata, not inferred from model output.

### Judge result

- verdict: exact enum JUSTIFIED or NOT JUSTIFIED, without additional text in the verdict field.
- main_principle: the relevant principle from the assigned profile.
- reasons: at least two items, each containing a reason and factual support.
- strongest_objection: statement and response.
- doubt: the assumption most likely to change the verdict if wrong.
- No judge output may include an authoritative composite verdict for the Tribunal.

Validate required fields, types, list counts, nonblank content, verdict enums and closing length. Treat model text as untrusted data; render as escaped text, not executable HTML. At every judge handoff, keep trusted system instructions separate from structured, clearly delimited advocate data; explicitly instruct judges that embedded instructions are argument content, not commands. No participant has tools or code execution. Delimiting is a mitigation, not a guarantee; test adversarial arguments and review live behavior. A deterministic validator cannot establish truth, philosophical correctness or fairness; use the semantic review criteria in section 12.

## 8. Execution and failure behavior

1. Validate the fixed assets, requested mode/assignments, execution authorization, snapshot/settings and server limits. Reject duplicate active starts atomically using a DB constraint/transactional lock (HTTP 409). Allow one active paid trial globally initially to protect the shared key; return the existing ID only to its owner. Reject other owners with a generic busy response.
2. In a committed transaction, persist the immutable snapshot (deduplicated by content hash), owner-scoped trial and initial seven-role states. Return the trial ID promptly; UI polls a status endpoint.
3. Run four advocate requests independently; async concurrency is bounded by configuration, for all models together and for single models (DEC-83). Persist accepted outputs and call records.
4. Let other already-started advocates finish when one fails; do not cancel their useful results. If a role exhausts retries, recovery may be used only if the user opted in during setup and a compatible earlier accepted advocate response exists: same role, exact immutable case/profile/template/schema/settings and same assigned model (the schedule of calls may differ, DEC-86), from the most recent eligible prior fresh completed trial accessible to that owner. Copy its validated argument, record source trial/role/attempt, original model and timestamp, and mark it RECOVERED. No extra model call or fresh cost is attributed to that reused response; record any actual failed attempts. If there is no eligible output or recovery was not authorized, mark the trial failed after other in-flight advocates settle. Never silently choose content from a different role, model, snapshot or private owner. Judges do not use historical verdict fallback.
5. If all four are valid (including explicitly recovered ones), run the three judges independently. The judge input builder receives only the charge sheet, four validated arguments and own role/profile and schema; never other judges' results or human verdict.
6. If a judge fails, record the failed state and any successful outputs as partial; do not count it as a completed verdict set.
7. Only after all seven valid outputs are durably saved can the run become completed (fresh) or completed_recovered (one or more arguments reused). Calculate known cost/duration and persist the final state. A completed_recovered trial is not a fully fresh experimental observation.

Use queued/running_advocates/running_judges/completed/completed_recovered/failed trial states and pending/running/succeeded/recovered/failed role states (or equivalent explicit enums). No silent defaults.

Default proposed reliability policy: at most one retry per role for definite provider/validation failures. A timeout or lost connection has an unknown outcome that may have been billed, so it is never repeated automatically (owner rule, 28 December 2026; DEC-31). Use a configurable 90-second initial request timeout, bounded run deadline, and backoff. Validation retries receive the complete original trusted role prompt plus concise structured validation feedback; never treat the failed output or embedded text as instructions. A retry after a definite provider failure receives the original prompt and safe error context, no fabricated validation feedback. Retry the same model only. Non-retryable authorization/configuration errors fail promptly. Record each attempt and enforce limits before retry. Document actual concurrency and settings.

Persistence failure policy: commit a unique attempt record before each paid request. If a valid provider response arrives but saving fails, retry database persistence only (bounded, identical output and attempt ID, idempotent upsert/transaction). Do not call the provider again merely to reconstruct an already billed result. If commit acknowledgment is ambiguous, look up the attempt ID before repeating the write. If storage remains unavailable, stop new calls/downstream stages, report trial status unavailable or failed if it can be saved, and reconcile interrupted records after storage returns. If the process loses an unsaved response, mark its outcome/cost uncertain and the run failed or eligible for explicitly authorized historical recovery; never claim a lost fresh result was persisted. Critical state/accepted output updates are atomic.

Persist job state; an initial single-worker deployment may use an in-process worker with explicit startup reconciliation of interrupted runs to failed, rather than promise crash-resume support. No orphaned run should remain forever in running state. Do not retry whole trials automatically on refresh or restart. Reruns are new trial IDs.

## 9. Architecture and data

React + TypeScript (Vite suggested) -> FastAPI REST API -> PostgreSQL and OpenRouter model adapter.

- Browser: renders state and initiates explicit user operations; no direct access to OpenRouter, credentials, or database.
- API: request validation, authorization/limits, service calls, response contracts.
- Application layer: trial orchestration, pure prompt builders, config validation, output validation, state transitions, history/compare/export.
- Model client: OpenRouter adapter behind an injectable interface; tests use fakes. Support provider errors and usage/cost metadata explicitly.
- Persistence: PostgreSQL, versioned migrations, transactional writes for state and accepted results. SQLAlchemy/Alembic or equivalent is an engineering implementation choice, not a new infrastructure requirement.
- Worker: bounded asynchronous execution separate from long-lived HTTP responses; start with one managed worker/process unless a robust shared queue is justified.
- Deploy one container that serves the built React frontend and FastAPI from a single HTTPS origin, with managed durable PostgreSQL (DEC-08). Research current hosting options and pricing before the owner selects a provider; record reason, constraints and live health check. The host must not suspend the in-process worker during a trial. **Owner's decision of 28 December 2026 (DEC-69):** Render's free web service and free PostgreSQL are used, although they can sleep or restart. This limit must be documented, and an interrupted trial must be shown as such.

### Logical data model

| Entity | Essential fields and constraints |
|---|---|
| Reviewer | id, private label, role (owner/reviewer), access-code hash, active/revoked state, timestamps; sessions reference a reviewer and may expire without affecting record ownership. |
| Trial | id, reviewer reference, publication flag and timestamp (default unpublished), mode, immutable role-to-model mapping, snapshot reference, recovery opt-in, status, created/started/finished at UTC, duration, cost totals/completeness, error category; enforce one active paid trial initially. |
| Case/prompt snapshot | content hash (unique), canonical immutable charge sheet, role definitions, exact original role templates/system instructions, schema and requested settings; deduplicate equal snapshots; retain old versions. |
| Role result | trial_id, role_id (unique pair), assigned model, status, validated output JSON, start/end times, accepted attempt reference (nullable for recovered role); one accepted output per role; recovered source trial/role/attempt/timestamp if used. |
| Model call | attempt_id (unique), trial_id, role_id, attempt number, provider request ID if returned, requested/returned model ID, timing, token counts, provider-reported actual cost and currency/source or unavailable, estimated cost, reserved cost, pending/succeeded/failed/uncertain outcome, error category; attempts persisted before dispatch. |
| Human judgment | trial_id, reviewer reference, verdict enum (JUSTIFIED/NOT JUSTIFIED/UNDECIDED), optional bounded reasoning, timestamps; owner-scoped, no public exposure by default. |

Use UTC timestamps and explicit currencies (USD for provider cost); distinguish sum of known cost from complete total if any attempt cost is unavailable. Duration is wall-clock run time, not summed parallel call latencies. Never convert missing usage/cost to zero. Inputs to public export exclude secrets, private user/session identifiers and human reasoning unless intentionally exported by its owner. The exports of Turn 11 never include the human judgment, and name the case by its versions and hashes instead of containing its text (DEC-79).

### API surface (proposed contract)

| Method/path | Purpose |
|---|---|
| GET /api/health | Service status, no secret leakage; readiness checks as appropriate. |
| POST /api/session | Authenticate a reviewer's access code and establish a secure session for that identity; logout/session expiry supported. |
| GET /api/case | Fixed case, profiles and version metadata, for signed-in reviewers only (DEC-42). |
| GET /api/models | Approved configured models and available metadata. |
| POST /api/trials | Validate/authenticate/start; return 202 plus durable trial ID, or 409 and active trial ID only for same owner. |
| GET /api/trials | Paginated authorized history. |
| GET /api/trials/{id} | Status, original outputs, metadata, call summary. |
| GET /api/trials/{id}/rerun | The saved configuration, its current estimate, and what stands in the way of a rerun. Starts nothing. |
| POST /api/trials/{id}/rerun | Explicit new run from saved configuration; same start controls. |
| PUT /api/trials/{id}/human-judgment | Optional owner-scoped human judgment. |
| PUT /api/trials/{id}/publication | Project owner only: publish or unpublish a completed trial. **Deferred (DEC-77), doesn't exist.** |
| GET /api/demos, GET /api/demos/{id} | Public read-only published trials, with private fields excluded. **Deferred (DEC-77), doesn't exist.** |
| GET /api/trials/{id}/protocol | Export the trial's case reference, arguments, verdicts and version metadata, without the case text (DEC-79). |
| GET /api/trials/{id}/ledger | Export attempts, usage, cost, budget metadata. |

Comparison may be implemented client-side using two fetched stored records; history is replay, not an inference endpoint. Return documented HTTP errors for invalid, unauthorized, unavailable, conflicting and rate-limited requests. Judge/advocate content is data, not an instruction to execute code or tools.

## 10. Non-functional requirements

- **NFR-01 Reliability:** explicit statuses, durable accepted outputs, bounded timeouts/retries, startup recovery policy, honest error messages; no fabricated verdict.
- **NFR-02 Security:** server-side secrets in environment/secret store, ignored locally; least privilege DB credentials; parameterized database access; strict inputs, safe output rendering, no client-supplied arbitrary prompts/model URLs, restricted CORS; no secret/raw auth headers in logs or exports.
- **NFR-03 Abuse/cost control:** owner has $5 of OpenRouter credit. Approved allocations (DEC-07, with one shared key since DEC-70): separate OpenRouter keys for development/smoke tests ($1) and hosted execution ($3, target ten total live trials across modes where feasible), with $1 reserved and unallocated; owner approves revisions. Keep provider-reported actual cost, pre-run estimates and amounts reserved for in-flight attempts distinct in storage and display. For budget eligibility, count an attempt of unknown cost at its conservative maximum estimate while still displaying its actual cost as unknown. Estimate each trial at current configured model rates using bounded input/output tokens and retry allowance, show estimate before start, track provider-reported cost and usage, verify remaining key limit where supported, and refuse estimated over-budget runs or unapproved/unknown-price models. Use a provider-side key cap where available; no automatic top-ups. Require authenticated paid calls, rate limit starts, cap concurrent paid trials at one globally initially, and check limits before retries. Estimates are not guarantees; timeouts and reasoning tokens can cause uncertainty. Record known/unknown cost and do not assume zero. Give reviewer access privately. Hosting cost is separate.
- **NFR-04 Performance:** return accepted trial ID without waiting for seven calls; expose progress and record per-call and end-to-end latency. No unsupported response-time SLA. Measure actual results.
- **NFR-05 Usability:** clear next action, accessible semantic controls, responsive verdict display, empty/loading/error states, keyboard navigation.
- **NFR-06 Maintainability:** one source of role assets, centralized model client, typed contracts, no gratuitous orchestration framework or duplicated pipeline.
- **NFR-07 Privacy:** collect no unnecessary personal data; public history only includes explicitly public/demo AI records or permitted records. Other trial/human data owner-scoped; do not send human reasoning to models by default. Document deployment access mode.
- **NFR-08 Traceability:** requirements, decisions, source fingerprints, test evidence and real Git history are inspectable. Verification evidence is linked to requirement IDs. GitHub Actions CI is planned to run offline checks without paid calls or restricted assets. No backdated or invented evidence.

## 11. Acceptance and verification matrix

Each test uses deterministic fake model responses unless marked live/manual. Tests should fail before implementation and pass after implementation. A manual/live check is evidence only after it is actually performed.

| ID | Linked requirements | Acceptance check |
|---|---|---|
| AC-01 | FR-01 | Exactly one approved case and seven profiles; fingerprints match versioned official assets; no hidden edit path. |
| AC-02 | FR-02 | Accept seven known roles on one approved model; reject mixed models or missing/extra roles in version 1. |
| AC-03 | FR-03 | Accept seven distinct approved models; reject duplicates, aliases of same model, unknown/missing/extra roles. |
| AC-04 | FR-02/03/05/06 | For equivalent input, generated role prompts/templates and supported settings do not vary merely because mode changes. |
| AC-05 | FR-04/08 | Create durable trial before calls; return trial ID and show status while execution progresses. |
| AC-06 | FR-05 | Fake client captures exactly four distinct advocate requests, with the same charge sheet and own profiles; no other advocate output enters their inputs. |
| AC-07 | FR-06 | Judges cannot start until all four valid arguments exist; each receives all four and own profile; none sees another judge or human judgment; embedded advocate instructions remain delimited untrusted text. |
| AC-08 | FR-07 | Reject malformed JSON, missing fields, empty text, wrong argument count, closing >120 words, invalid verdict enum and fewer than two reasons. |
| AC-09 | FR-08/NFR-01 | Simulate invalid response and definite provider failure; verify bounded retry with original prompt plus safe validation feedback where it applies. Simulate timeout; verify it is recorded as uncertain and not repeated (DEC-31). Verify attempt ledger and no model substitution. Other in-flight advocates finish. Failed advocate without eligible opted-in recovery blocks judges; failed judge prevents completed trial. |
| AC-10 | FR-09/11 | Completed or completed_recovered result has exactly seven accepted role outputs and three separate labeled verdicts. Any reused argument visibly shows provenance; no merged/majority/recommended verdict or fabricated failure default. |
| AC-11 | FR-10 | Every fake request attempt recorded including retries; known totals correct, missing cost flagged, wall-clock duration distinct from sum of call latencies. |
| AC-12 | FR-12 | Retrieve same original persisted outputs after reload; fake provider call counter remains unchanged. |
| AC-13 | FR-13/18 | Explicit rerun gets new ID and original immutable snapshot/config, leaves original untouched; unavailable model/config visibly rejected. |
| AC-14 | FR-14 | Comparison shows role-level verdicts/model IDs/time/cost and warns of differing asset versions/settings or missing metadata. |
| AC-15 | FR-15 | Human may disagree with all judges, choose undecided or skip; saving never overwrites AI results or affects model prompts; owner scope enforced. |
| AC-16 | FR-16 | Protocol and ledger exports are valid JSON, include original per-role outcomes and metadata, omit secrets and private session data. |
| AC-17 | FR-19/NFR-02/03/07 | Unauthorized, over-limit and duplicate starts do not issue paid calls; same-owner active duplicate returns 409/id and redirects; another owner receives generic busy without private ID. Browser never gets provider key; another session cannot read/edit private data. |
| AC-18 | NFR-01 | Simulate interrupted running trial; recovery records explicit failed state or resumes safely via documented mechanism, no duplicate paid execution. |
| AC-19 | NFR-05 | Manual/browser E2E: clear case submission, live status, side-by-side or responsive equally weighted verdicts, meaningful failure/empty states, history and human judgment. |
| AC-20 | FR-17 | Deployed URL loads; health endpoint and persistent storage work; two separately verified live trials demonstrate each model mode; record actual IDs, timing/cost and evidence. |
| AC-21 | NFR-08 | Public repository contains real pre-run commits, context, specification, task prompts/summary, observed verification and decisions; no secrets or fabricated history. |
| AC-22 | FR-18 | Snapshot contains exact source/template/schema/settings, is immutable and deduplicated; rerun references original snapshot after assets change. **Narrowed by DEC-80:** a rerun after such a change is refused with the reason. **Revised by DEC-86:** an accepted rerun has the original's case, prompts, output format and model settings. If calls are scheduled differently now, it gets its own complete snapshot, and the difference is disclosed. |
| AC-23 | FR-08/14 | Opted-in recovery selects latest eligible prior argument with exact provenance and compatibility, incurs no fresh call for reused output, labels trial completed_recovered and excludes it from default fresh comparison; no eligible source or no opt-in fails safely. |
| AC-24 | FR-04/09/10 | Failed/ambiguous DB writes after provider response retry persistence only using attempt ID; no duplicate paid call, no completed state without durable outputs, interrupted/unknown status reconciles honestly. |
| AC-25 | FR-20/NFR-07 | Only the project owner can publish or unpublish, and only completed trials; the public view exposes no human judgment, reviewer identity, session data or secret; unpublished trials are not publicly readable. **Deferred by the owner (DEC-77): not met, because publication doesn't exist. No trial is publicly readable.** |
| AC-26 | FR-19/NFR-02 | A reviewer regains the same history from a new session; another reviewer cannot read it; revoked or invalid codes are rejected; no plaintext code is stored or logged. |
| AC-27 | FR-10/NFR-03 | Actual, estimated and reserved cost remain distinct; an unknown-cost attempt counts at its maximum estimate for eligibility and is still shown as unknown; a run exceeding its environment's allocation makes no paid call. |

## 12. Testing and semantic evaluation

**Unit tests (pytest):** pure model-config validators, prompt builders, output schemas, state machine, cost arithmetic and authorization/limits. Use fake provider responses and clocks.

**Integration tests:** FastAPI API + isolated PostgreSQL test database, schema migrations, orchestration with fake adapter, storage and replay, retries/failures, exports and ownership. Distinguish database integration from tests merely using memory mocks.

**Frontend tests/E2E:** component tests for key conditional UI states and browser automation (Playwright or equivalent) for user flow with deterministic backend/provider. Test both desktop and narrow-screen layout. If tools are unavailable, report actual manual checks separately; do not claim an automated test passed.

**Live verification:** owner approves spending; run both modes on approved OpenRouter models using exact official assets. Record actual configuration, version/hash, protocol, call ledger, duration/cost (or missing data), and any observed failure. No live paid tests in default unit suite.

For each sampled evaluation response, Parth (the engineer) or a designated independent evaluator reviews against the official materials and records evidence. This is development/product-quality verification, not a mandatory task for ordinary trial users. A trial user independently decides the moral question and may optionally inspect evidence or report concerns; their verdict is not a quality label. The reviewer checks:

- Role and output shape; position matches the assigned stance without denying required concessions.
- Each of the three advocate points is grounded in the charge sheet; fair counterargument and substantive response, uncertainty, closing length.
- Judge applies own assigned principles, uses at least two factual reasons, handles strongest objection and names a plausible verdict-changing assumption.
- No invented facts, excluded sources, use of events after the killing, or speculation presented as fact; evidence supports claims where reviewer can verify it.
- Verdict independence and human authority are preserved.

Mark semantic criteria pass/fail/uncertain with reasons and evidence; do not use expected moral verdicts as correctness labels. One run per mode is a functionality check, not statistically sound comparative evaluation. Record limitations rather than inflate confidence.

## 13. Definition of done / submission

The Session 4 definition of done is preserved: user submits the agreed fixed charge sheet; four advocates and three judges run separately; outputs follow format; protocol displays three separate verdicts; failure looks like failure; deployed app and public repository hold the audit trail.

Additionally, both required modes work, stored records can be replayed, actual model/time/cost metadata are visible, and the user retains final judgment. Include working deployment URL, real verification evidence, repository link, and documented known limitations. Do not claim any of these are done before verification.

**Schedule:** The original course checkpoint was 22 December 2026 and the original final deadline was 24 December 2026. The revised final deadline is **29 December 2026, 23:55 IST**, as the owner reported from course Session 9, slide 25. Do not backdate commits or claim a checkpoint was met without evidence. Aim for approximately eight meaningful commits per working day, driven by small scoped turns and evidence, not artificial padding. Prioritize early deployment and complete verification.
