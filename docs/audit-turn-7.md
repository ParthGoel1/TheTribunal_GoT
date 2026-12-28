# Independent engineering audit after Turn 7

**Audited commit:** `49337ac69a534edd7084220913f375c613f75cd2` on `main`, clean tree, 28 December 2026
**Published commit:** `b3882aa` (end of Turn 6). Local `main` is 12 commits ahead and 0 behind.
**Pre-run checkpoint:** the clean commit `49337ac`. No application code, specification or decision was changed.
**Not done:** no live model call, push, deployment or purchase.

**Independence.** The auditor is the same kind of agent (Claude Code) that wrote the code. It re-ran checks and tested behavior directly instead of relying on the logs, but this is not a human review. See A7-18.

## 1. Executive summary

The foundation is good. The seven-role workflow, strict output checks, database rules and private access work locally with a fake model. All 675 backend and 183 frontend tests passed again, as did the container smoke test. No secret or private case text was found in Git history.

**The project is not ready for a paid model call.** It has no budget guard. It also handles common provider behavior badly: rate limits, truncated replies and unexpected metadata. Fault injection showed that a valid reply can be lost because of one odd metadata value.

**The product is also incomplete.** The person cannot yet record a judgment, although that is its central promise. Comparison, rerun, export and publication are missing too.

**Recommendation: do not start Turn 8 as planned.** Do a short hardening turn first, then split Turn 8 into an offline part and a separately approved live part.

| Severity | Count | Findings |
|---|---|---|
| Critical | 0 today | A7-06 becomes critical if live calls are enabled without it |
| High | 7 | A7-01, 04, 05, 06, 07, 08, 09 |
| Medium | 16 | A7-02, 03, 10 to 23 |
| Low | 5 | A7-24 to 28 |

## 2. Overall assessment and completion estimate

**About 60 to 65% complete.** The specification has 55 requirements and acceptance criteria. Counting verified as 1, insufficiently verified as 0.75, partial as 0.5 and missing as 0 gives 35.5 of 55, or 65%. The lower end allows for the remaining work being the least predictable: real models, hosting and semantic evaluation.

| | Verified | Insufficiently verified | Partial | Not implemented |
|---|---|---|---|---|
| Functional (20) | 9 | 1 | 5 | 5 |
| Non-functional (8) | 2 | 2 | 4 | 0 |
| Acceptance (27) | 13 | 3 | 5 | 6 |

"Verified" means verified **with a fake model**. No requirement has been shown with real model output.

**Where things work**

| Place | What works |
|---|---|
| Local, with database and case files | Sign-in, briefing, simulated trials, progress, recovery, history, replay |
| Render preview (Turn 6 code) | Health, model list, setup check, samples. No sign-in, case, database or stored trials; `/api/session` answers 404 |
| Synthetic samples only | Every argument and verdict shown so far |

## 3. Requirements traceability matrix

**V** verified, **I** implemented but insufficiently verified, **P** partial, **N** not implemented. Paths are under `backend/app`, `backend/tests` or `frontend/src`. All evidence is local unless stated.

### Functional requirements

| ID | Requirement | Status | Source | Tests and evidence | Gap |
|---|---|---|---|---|---|
| FR-01 | Exact case and seven profiles | V | `case_assets.py` `load_case`; `case/` | `test_case_assets.py`, `test_private_case.py`; audit: all 262 strings found in the source pack, 18,813 characters | Not on Render, by design |
| FR-02 | One model for seven roles | V | `model_config.py` `configuration_issues` | `test_model_config.py`, shared JSON cases | Synthetic list only |
| FR-03 | Seven distinct approved models | I | Same | Same | No approved real list; two IDs for one underlying model need human review |
| FR-04 | Durable trial before inference | V | `store.py` `start_trial`; `trial_api.py` | `test_store.py`, `test_trial_api.py`; browser | None |
| FR-05 | Four independent advocates | V | `pipeline.py` `conduct_trial`; `prompts.py` | `test_pipeline.py`, `test_prompts.py` | Real compliance unknown |
| FR-06 | Judges after four arguments, isolated | V | Same, plus `check_trial` trigger | Same, `test_schema.py` | Real compliance unknown |
| FR-07 | Strict output contracts | V | `contracts.py` | `test_contracts.py`; audit: 20,000 mutated replies gave no unexpected error | Shape only |
| FR-08 | States, timeouts, retries, recovery | P | `pipeline.py` `_play_role`; `store.py` `recover_argument` | `test_pipeline.py`, `test_store_recovery.py` | No real backoff or run deadline (A7-04) |
| FR-09 | Original outputs, no merged verdict | V | `store.py`; triggers | `test_store.py`, `test_schema.py` | None |
| FR-10 | Record every attempt | P | `model_calls`; `journal.py` | `test_store.py`, `test_execution.py` | Missing cost and provider fields (A7-07) |
| FR-11 | Protocol, verdicts, economics | P | `results/`, `trials/` | `TrialView.test.tsx`, `TrialPage.test.tsx`; browser | Little economic or configuration detail (A7-20) |
| FR-12 | Replay without inference | V | `trial_api.py` `get_trial` | `test_trial_api.py`; smoke test | None |
| FR-13 | Rerun from the original snapshot | N | None | None | A7-10 |
| FR-14 | Compare two trials | N | `store.py` `comparable_trials` (query only) | Query test only | No API or screen |
| FR-15 | Human verdict | N | `human_judgments` table only | Schema tests only | A7-09 |
| FR-16 | JSON exports | N | None | None | A7-23 |
| FR-17 | Deployed with real execution | P | `Dockerfile` | Smoke test; live checks | No hosted database, sign-in or models |
| FR-18 | Snapshots rebuild history | P | `snapshots.py` | `test_snapshots.py`, `test_schema.py` | Immutable, but a stored snapshot cannot be run (A7-10) |
| FR-19 | Reviewer identity, private, no overlap | V | `access.py`, `session_api.py`, indexes | `test_access.py`, `test_session_api.py`, `test_store.py`; browser | Local only; see A7-08 for hosting |
| FR-20 | Owner publishes trials | N | `published_at` column only | Schema tests only | A7-23 |

### Non-functional requirements

| ID | Requirement | Status | Source and tests | Gap |
|---|---|---|---|---|
| NFR-01 | Reliability | P | `execution.py`, `reconciliation.py`; `test_crash.py` | A7-01 to 04, 12, 13 |
| NFR-02 | Security | P | `access.py`, `http_rules.py`; `test_session_api.py` | A7-08, 11, 24 |
| NFR-03 | Cost control | P | Paid-trial index; `test_store_recovery.py` | Only the concurrency limit exists (A7-06) |
| NFR-04 | Performance, prompt start | I | `trial_api.py`, `worker.py`; `test_trial_api.py` | No real latency measured |
| NFR-05 | Usability | I | `frontend/src`; axe component tests; browser | A7-16, 17; no screen reader, Safari or Firefox |
| NFR-06 | Maintainability | V | One pipeline, one role table, typed contracts | `store.py` is large (A7-22) |
| NFR-07 | Privacy | V | Private endpoints, `no-store`; `test_session_api.py` | Publication and exports still to be built |
| NFR-08 | Traceability | P | `docs/`, Git history | A7-14, 18, 19 |

### Acceptance criteria

| ID | Criterion | Status | Main evidence | Gap |
|---|---|---|---|---|
| AC-01 | Exact assets | V | `test_case_assets.py`, `test_private_case.py` | The private check is skipped without the files |
| AC-02 | Version 1 rules | V | `test_model_config.py` | None |
| AC-03 | Version 2 rules | I | Same | Aliases cannot be tested without a real list |
| AC-04 | Prompts do not vary by mode | V | `test_pipeline.py`, `test_prompts.py` | None |
| AC-05 | Trial saved first, progress shown | V | `test_trial_api.py`; browser | None |
| AC-06 | Four isolated advocate requests | V | `test_pipeline.py`; audit check with the real case | None |
| AC-07 | Judge inputs and delimiting | V | `test_prompts.py`, `test_pipeline.py` | Real resistance unknown |
| AC-08 | Invalid output refused | V | `test_contracts.py` | None |
| AC-09 | Retry and unknown outcomes | V | `test_pipeline.py`, `test_execution.py` | Works as written; the policy is weak for real providers |
| AC-10 | Seven results, no merged verdict | V | `test_pipeline.py`, `TrialView.test.tsx` | None |
| AC-11 | Attempts and totals | I | `test_store.py` | Never exercised with provider metadata |
| AC-12 | Replay unchanged | V | `test_trial_api.py`; smoke test | None |
| AC-13 | Rerun | N | None | A7-10 |
| AC-14 | Comparison | N | None | A7-23 |
| AC-15 | Human judgment | N | None | A7-09 |
| AC-16 | Exports | N | None | A7-23 |
| AC-17 | Access, limits, duplicates | P | `test_trial_api.py`, `test_session_api.py` | "Over-limit" is not built |
| AC-18 | Interrupted trials | V | `test_crash.py`; smoke test | A7-02, 03 are uncovered variants |
| AC-19 | Full browser journey | P | Manual only | Human judgment missing; no automation |
| AC-20 | Deployed, two live trials | P | URL and health only | Storage and live trials |
| AC-21 | Honest public record | P | Git history, `verification.md` | A7-18 |
| AC-22 | Snapshots | P | `test_snapshots.py` | "Rerun references original snapshot" |
| AC-23 | Recovery | V | `test_store_recovery.py`; browser | None |
| AC-24 | Failed saves repeat only the save | I | `test_execution.py`, `test_crash.py` | Fails for unusual metadata (A7-01) |
| AC-25 | Publication | N | None | A7-23 |
| AC-26 | Codes and sessions | V | `test_access.py`, `test_session_api.py` | None |
| AC-27 | Budget | N | Columns only | A7-06 |

## 4. What has been done particularly well

- **Unknown outcomes are never repeated.** Attempts are saved before the call and replies before the check. Killing the app, killing the database and dropping connections caused no repeated call.
- **PostgreSQL enforces the important rules.** Simultaneous starts, state changes, exact recovery sources and accepted results hold whatever the application does.
- **Prompts are cleanly separated.** Each role received only its own profile. Model text stays inside escaped JSON, and retry feedback never quotes the rejected reply.
- **Access control is careful.** Random codes, hashed storage, revocable sessions, a strict cookie, and missing-looking answers for other people's trials.
- **Honest presentation.** Simulated content is always labeled, unknown cost is never zero, and nothing combines the verdicts.
- **The logs admit mistakes,** including an invalid early test result and checks that were not done.

## 5. Confirmed defects

Each was reproduced or read directly in the code. Fault tests used throwaway databases and scripts outside the repository. Effort: **S** under an hour of agent work plus review, **M** a few hours, **L** a full turn. "When" is relative to Turn 8; "first paid call" means it can be done inside Turn 8.

### A7-01 High: unusual metadata loses a paid reply
- **Evidence:** `store.py:854-876`, `execution.py:73-82`. A negative or oversized token count, a negative latency or cost, a huge cost, or a non-text request ID made the save fail. The reply text was not kept, the attempt became `uncertain`, and the trial failed. A `NaN` cost was accepted, and the trial total became `NaN`.
- **Problem:** the reply and its optional details are saved in one statement. A permanent error is also repeated for about 30 seconds as if storage were down.
- **Impact:** a paid, valid result is discarded.
- **Fix:** clean metadata when `Reply` is created, turning unusable values into unknown. Do not repeat permanent database errors.
- **Effort:** S. **When:** before Turn 8.

### A7-02 Medium: a healthy trial can be ended by another process
- **Evidence:** `store.py:663-701`. When the runner's lock connection dropped, a second process marked the running trial `interrupted`. A second *paid* trial was then admitted while the first call was still in flight.
- **Problem:** a missing lock is taken as proof that the runner is gone. Within one process, `_claimed` prevents this.
- **Impact:** needs both a dropped connection and two processes, as during a deployment. The old runner made no further calls, so spending stays bounded, but the global limit is briefly broken.
- **Fix:** do not settle a trial whose newest pending attempt is younger than the call timeout plus a margin.
- **Effort:** S. **When:** before Turn 8.

### A7-03 Medium: a frozen database connection blocks a trial without limit
- **Evidence:** `database.py:24-26` sets only a connection timeout. With PostgreSQL paused, the runner was still blocked after 20 seconds although its repeats totaled 0.2 seconds. It continued once the database resumed.
- **Problem:** there is no statement timeout or keepalive. The process still holds the trial in `_claimed`, so reconciliation skips it.
- **Impact:** a silently dropped connection can block the reviewer, and all paid trials, until the operating system gives up or the app restarts.
- **Fix:** set statement and lock timeouts, TCP keepalives and a user timeout.
- **Effort:** S. **When:** before Turn 8.

### A7-04 High: retries do not suit real rate limits
- **Evidence:** `pipeline.py:56` and `:204-207` wait a fixed second. `ModelError` (`:70-75`) cannot carry a waiting time. In a test, two refusals one second apart failed the trial after three other advocates had answered. The specification asks for backoff and a bounded run deadline; neither exists.
- **Problem:** OpenRouter can send `Retry-After`, for example 60 seconds.
- **Impact:** one short rate limit wastes a mostly paid trial.
- **Fix:** let the error carry a delay, respect it up to a limit, use a longer default with variation, and add an overall deadline.
- **Effort:** S to M. **When:** first paid call.

### A7-05 High: truncated replies are repeated with the same limit
- **Evidence:** `Reply` (`journal.py:37-46`) has no finish reason. A cut-off reply is reported as `invalid_json` and retried with the same 2,000 tokens (`pipeline.py:53`, `:196-200`).
- **Problem:** OpenRouter documents that a reasoning model can use the whole limit on reasoning and return empty content, and that retrying does not help.
- **Impact:** two paid calls and a failed trial, with a misleading explanation.
- **Fix:** record the finish reason, treat truncation as its own category without a repeat, and set the limit and reasoning effort per approved model.
- **Effort:** S to M. **When:** first paid call.

### A7-08 High: strangers can lock every reviewer out behind a proxy
- **Evidence:** `access.py:189-219`, `session_api.py:78-82`. In the container with default settings, ten wrong codes from ten forwarded addresses blocked an eleventh address holding a **valid** code (429). With every proxy trusted, a changing fake header avoided the per-address limit, and 100 failures then blocked everyone.
- **Problem:** the app sees the proxy as one client. The limit of 100 for everybody also lets one attacker block all sign-ins, even with correct addresses.
- **Impact:** nobody can sign in for 15 minutes, repeatedly. Render is not affected today because sign-in is off there.
- **Fix:** test the real client address at the chosen host. Replace the global block with a delay or a cap on simultaneous checks; codes with 100 random bits do not need a lockout.
- **Effort:** M. **When:** before hosted sign-in, not before Turn 8.

### A7-12 Medium: shutdown is shorter than one model call
- **Evidence:** `worker.py:20`, `main.py:45` allow 20 seconds; a call may take 90. The longest normal trial is about six minutes: two stages, each with two calls of up to 90 seconds. Locally, default `docker stop` killed a stopping container after about 3 seconds; with a 30-second allowance it finished cleanly.
- **Problem:** Render allows 30 seconds by default and 300 at most, so even its maximum cannot cover the worst case.
- **Impact:** deploying or restarting during a trial loses paid calls. They are settled honestly and never repeated.
- **Fix:** raise both limits together, and never deploy while a paid trial runs. Resumable trials are not worth building for ten runs.
- **Effort:** S. **When:** before hosted paid trials.

### A7-13 Medium: one unexpected error stops reconciliation for good
- **Evidence:** `reconciliation.py:20` and `:38` catch only storage errors. After an injected `RuntimeError`, the background task was dead and nothing reported it.
- **Impact:** later interrupted trials stay unfinished and block their reviewer until a restart. No natural trigger was found.
- **Fix:** catch and log every ordinary exception in the loop.
- **Effort:** S. **When:** before Turn 8.

### A7-15 Medium: a finished trial's record can still change
- **Evidence:** `migrations/versions/0002_retries_and_recovery.py:139-151` never checks the trial's state. After a trial had failed, a late reply was accepted: the attempt went from `uncertain` to `received`, with a cost, while its role stayed `uncertain`. `database.md` says an attempt cannot change after its trial ends.
- **Impact:** the immutability claim is false in this case. Keeping a late reply is useful, but it should be deliberate.
- **Fix:** refuse the change, or store late replies and later cost corrections in a separate append-only table. The second also serves A7-07.
- **Effort:** S to M. **When:** before Turn 8.

### A7-16 Medium: starting a trial is far down a very long page
- **Evidence:** after sign-in, setup begins 3,958 px down at 1280 px wide, and 9,399 of 10,599 px down at 375 px. There is no link to it.
- **Impact:** a first-time reviewer may not find the main action.
- **Fix:** add a "Set up a trial" link near the top, or a separate page.
- **Effort:** S. **When:** later.

### A7-17 Medium: a trial page has no case material and no next step
- **Evidence:** `trials/TrialPage.tsx`. Finished and failed trials offer no link in the content. Time and cost come last, 3,295 px down. The specification asks for the case material alongside the results.
- **Fix:** link to the charge sheet, move time and cost up, and offer "Set up another trial".
- **Effort:** S. **When:** with the human-judgment work.

### A7-19 Medium: approvals are recorded inconsistently
- **Evidence:** `decisions.md:3` says all entries were approved on 24 December, but many were made on 28 December. 25 lines still say "for owner review", while `verification.md` says they were accepted.
- **Impact:** a reader or fresh agent cannot tell what the owner approved.
- **Fix:** give each decision a status and date.
- **Effort:** S. **When:** before Turn 8.

### Low-severity defects

| ID | Defect | Evidence | Fix | Effort, when |
|---|---|---|---|---|
| A7-24 | No content security policy, frame, content-type or referrer headers. `/docs` is public. | `main.py:67-70`; live and container checks | Add headers; turn off public docs | S, before hosting |
| A7-25 | A simulated lost connection says it "may still have been charged", beside "Nothing was spent". | `wording.ts:90-95` | Reword for simulated trials | S, later |
| A7-26 | A changed prompt is reported as changed case files. | `execution.py:106-108`, `wording.ts:41-43` | Accurate wording | S, with A7-10 |

## 6. Potential risks and unverified assumptions

### A7-14 Medium: no CI and no automated browser test
- **Evidence:** there is no `.github` directory or browser-test tool. The development-server sign-in fix (`e597762`) has no regression test; the audit confirmed it by hand (own site 200, other sites 403).
- **Impact:** regressions depend on someone remembering to run checks.
- **Fix:** GitHub Actions running the existing offline suites, plus one browser journey.
- **Effort:** M. **When:** before Turn 8 for CI; the browser journey later.

### A7-18 Medium: little evidence of independent human verification
- **Evidence:** all 54 commits carry the agent's co-author line, and the agent wrote every acceptance entry. Time between the final evidence commit and recorded acceptance was about 2.5 minutes for Turn 5, 1.5 for Turn 6 (including a deployment) and **28 seconds** for Turn 7, which added thousands of lines.
- **Problem:** commit times cannot show whether review happened earlier or elsewhere. The repository simply holds no proof that it did.
- **Impact:** weakens a central course requirement.
- **Fix:** the owner runs a short checklist personally and records, in their own words, what was tried, seen and questioned. Do not reconstruct past reviews.
- **Effort:** S for each turn. **When:** starting now.

### A7-21 Medium: provider routing can change the experiment silently
- **Evidence:** no adapter exists yet. OpenRouter's documentation says providers may ignore unsupported parameters unless `require_parameters` is set, and that provider fallback is on by default.
- **Impact:** temperature or the output format could be dropped, or a different provider could serve the same model.
- **Fix:** require parameters, turn fallback off or record the provider, and store what was actually used.
- **Effort:** S. **When:** first paid call.

### A7-28 Low: public endpoints are unthrottled
- **Evidence:** `/api/storage` opens a database connection for each anonymous request, and health shares its worker threads. With 45 such requests against a frozen database, health took 2 seconds.
- **Fix:** cache the storage status briefly and make health independent of the shared threads.
- **Effort:** S. **When:** before hosting.

### Not verified in this audit
- Safari, Firefox, real phones and a real screen reader.
- The real client address behind Render's proxy.
- A hosted database, its backups and its connection behavior.
- The final page after a judge failure in the browser: the audit saw the failed first attempt but signed out before the end. Automated tests and the sample cover it.

## 7. Architecture and overengineering assessment

**Verdict: sound, but heavier than ten paid trials need. Keep it.** The backend has roughly 3,700 lines of application code, 560 of migrations and 5,400 of tests. The frontend has about 2,600 lines plus 1,600 of tests. Most of the extra weight protects paid calls and records, and it works. Rewriting it would add risk without benefit.

| Area | Assessment |
|---|---|
| Separation of concerns | Good. Thin API handlers, pure prompts, one pipeline. |
| `Journal` interface | Justified: two real implementations share one workflow. |
| Model client | Right shape, but too narrow for a real provider (A7-05, A7-07). |
| Triggers plus Python checks | Partly duplicated. Acceptable, because the database is the final authority. |
| Reconciliation every 30 seconds | More than strictly needed, but it covers outages. Keep. |
| Forward-only migrations | Justified: a downgrade would delete records, and restore was tested locally. |
| Dependencies | Lean: five backend and four frontend runtime packages, no known vulnerabilities. |
| Frontend | Clear structure and reusable parts. `SetupForm.tsx` (360 lines) mixes setup, samples and starting. |
| Duplicated validation | Python and TypeScript share the same test cases. Acceptable. |

### A7-22 Medium: `store.py` is too large
- **Evidence:** 961 lines covering reviewers, trials, attempts, recovery, claims, reconciliation and error translation.
- **Impact:** exports, comparison, judgments and budgets would push it well past 1,200 lines.
- **Fix:** put new features in new modules, and move recovery and reconciliation out when next changed. No separate rewrite.
- **Effort:** M. **When:** gradually, from Turn 8.

### A7-27 Low: unused and test-only parts
- **Evidence:** `comparable_trials`, `human_judgments`, `published_at` and the estimated and reserved cost columns have no feature yet. The `behavior` field in `trial_api.py:47-48` lets a client control the fake model.
- **Fix:** keep the planned parts, and remove or reject `behavior` when real models are configured.
- **Effort:** S. **When:** first paid call.

**Do not add** a job queue, an ORM, an orchestration framework, resumable trials or multiple workers.

### Reliability questions answered

| Question | Answer |
|---|---|
| Can reconciliation end a healthy slow trial? | Not in the same process. Yes with two processes and a dropped lock connection (A7-02). |
| Is a 90-second call compatible with the rest? | With locks and reconciliation, yes. With shutdown, no (A7-12). |
| Can an uncertain call be repeated? | No path was found. |
| Can concurrency protection be released wrongly? | Yes, briefly (A7-02). |
| Can a reviewer be blocked for good? | Normally no: about 30 to 90 seconds. Yes until a restart in A7-03 and A7-13. |
| Are the database limits scoped correctly? | Yes: one unfinished trial per reviewer, one paid trial overall. |

## 8. Security findings

No critical vulnerability was found.

| Area | Result |
|---|---|
| Code generation, storage, revocation | Sound: 100 random bits, salted scrypt, immediate revocation |
| Sessions and cookie | Sound: hashed tokens, 12 hours, `Secure`, `HttpOnly`, `SameSite=Strict` |
| Cross-site requests | Refused in tests, including a sibling subdomain |
| Access to other reviewers' trials | Looks missing; no leak found |
| SQL injection | Values are parameterized; the inserted SQL fragments are fixed constants |
| Script injection | React escapes model text; no raw HTML is used |
| Errors and logs | No input, code, token or database detail found |
| Git history | Every file version searched: no keys, no tracked private files, and one seven-word phrase shared with the pack, already known in `spec.md` |
| Container | Non-root, no private files |
| Dependencies | `npm audit` and `pip-audit`: no known vulnerabilities |
| Sign-in limit | **Confirmed defect, A7-08** |
| Security headers | **Confirmed gap, A7-24** |
| Public samples | Theoretical risk only: no rate limit, but little work per request |

### A7-11 Medium: the app uses the database owner account
- **Evidence:** with the owner account, a test could disable the protective triggers and drop a table. A restricted account was refused both, and still signed in and ran a full trial.
- **Impact:** a compromised or faulty app could remove the protections the records depend on.
- **Fix:** separate migration and application accounts. The tested rights were select, insert and update on trials, roles and attempts; select and insert on snapshots; select, insert and delete on sessions; select on reviewers, codes and the migration version; and update on `reviewers.revoked_at`, needed only for a row lock. Reviewer management needs its own rights.
- **Effort:** S to M. **When:** before hosting.

## 9. Test quality assessment

| Check run in this audit | Result |
|---|---|
| Backend tests, one full run | 675 passed in 95 seconds |
| Frontend tests | 183 passed |
| Branch coverage, backend | 96% |
| Lint, format, types, build, lock file | Passed |
| Container smoke test | Passed |
| Four concurrency tests, 25 times each | 100 of 100 passed |

**Strengths.** Tests use real PostgreSQL, separate databases, killed processes and killed containers. Assertions mostly check behavior and stored results. Tests name the requirements they cover.

**Weaknesses**
- **Fakes hide provider behavior.** Pipeline fakes return only text: no tokens, cost, finish reason or waiting time. That is why A7-01, 04 and 05 passed unnoticed.
- **Two processes are rarely tested together** with connection loss, which hid A7-02.
- **No whole-journey automation** (A7-14).
- **Untested error paths:** the API's "another trial is running" and "try again" answers (`trial_api.py:213`, `:223`).
- **AC-01 against the real files is skipped** where they are not installed, so CI cannot cover it.
- **Test modules import from each other,** so changing one can break others.

**The flaky test.** The explanation is correct and the fix is legitimate. The old version passed 25 of 25 runs here, so chance would not reveal it. Forcing one failure on each advocate made the trial complete, which is exactly what broke the old assertion. The new count of 13 failures across 16 tries always exhausts one advocate.

**RED and GREEN evidence.** Plausible and unusually candid, but self-reported. Tests and code were usually committed together, so history cannot confirm that a test failed first.

**Should become regression tests:** A7-01, 02, 03, 08, 13 and 15, plus the development-server fix.

## 10. Tribunal-specific and LLM readiness

### Fidelity to the official case

| Check | Result |
|---|---|
| Charge sheet and profiles preserved | Yes, compared with the original document |
| Each role sees only its own profile | Yes, checked with the real case |
| Judges see the charge sheet and four arguments only | Yes |
| Output rules match the pack | Yes. "One sentence" and factual support are left to people |
| Hindsight and evidence rules | Stated in every prompt |
| Same prompts in both versions | Yes |
| No collective verdict | Yes, in data, prompts and interface |

### Prompts, as a real model would see them

- **Word limit.** Models count words poorly. "120 words at most" will probably cause paid retries. Suggest aiming for about 90 words, keeping 120 as the check.
- **Verdict example.** The sample shape shows both verdicts in one string, with JUSTIFIED first. A weak model may copy it or lean toward the first option. Strict structured output reduces the first risk.
- **Fixed order.** Judges always read the defence first, so an order effect cannot be separated from a real preference. Keep it for comparability and state it as a limitation.
- **Strict parsing.** Code fences, introductions and visible reasoning are all rejected. That is right with enforced structured output and expensive without it.
- **Injection.** The separation is good practice. Resistance can only be shown with real models.

### A7-06 High: there is no budget guard
- **Evidence:** NFR-03 and AC-27 are not implemented. In a store-level test, 12 non-synthetic trials started one after another with no limit. The API refuses real models today (`trial_api.py:133`), so nothing can be spent.
- **Impact:** critical if live calls were enabled without it.
- **Fix:** prices in the approved list, an estimate before starting, an atomic reservation for the trial's worst case, a check before each retry, a limit on starts, and a provider-side key cap.
- **Effort:** M to L. **When:** first paid call.

### A7-07 High: calls cannot be accounted for fully
- **Evidence:** `Reply` and `model_calls` have no reasoning tokens, provider name, finish reason or cost source. `Journal.begin` (`journal.py:114`) cannot pass an estimate or reservation, although the store accepts them. `ModelError` cannot carry usage, and every refusal is stored as `model_error`. Settled attempts cannot take a cost learned later.
- **Problem:** OpenRouter can report an error inside a successful response, and may charge for a prompt that produced no content.
- **Impact:** costs would be missing or guessed, and failures hard to explain.
- **Fix:** extend the types and add a migration before writing the adapter.
- **Effort:** M. **When:** before the adapter, as the first part of Turn 8.

### OpenRouter readiness

| Need | State |
|---|---|
| No duplicate paid calls | Ready |
| Timeouts | Ready; one slow call can fail a trial |
| Structured output | Schemas are strict and simple; model support unverified |
| Errors and rate limits | Not ready (A7-04, A7-07) |
| Truncation and reasoning tokens | Not ready (A7-05) |
| Cost accounting and reservations | Not ready (A7-06, A7-07) |
| Capability differences | No fields in the approved list |

**Only real models can answer:** whether they follow role, evidence and hindsight rules; how often outputs fail the format; typical length, time and cost; and resistance to injected text.

### Experimental validity

**The application can support a descriptive comparison, not a controlled experiment.**

| Preserved for each trial | State |
|---|---|
| Requested model and role assignment | Yes |
| Prompts, case, profiles, schemas, settings | Yes, in the snapshot |
| Timestamps, attempts, recovery source | Yes |
| Returned model, tokens, cost | Columns exist; never filled by a real call |
| Provider, finish reason, parameters actually applied | **No** (A7-07, A7-21) |

### A7-20 Medium: comparison details do not reach the reviewer
- **Evidence:** `trial_api.py:62-69` leaves out each attempt's cost, times and requested model. The page shows no settings, tokens or per-role cost.
- **Fix:** add them with the ledger export.
- **Effort:** S to M. **When:** during Turn 8 or with comparison.

**Confounders to state openly**
- In Version 2 each model plays one role, so model and role effects cannot be separated.
- Judges in the two versions read different arguments.
- Outputs vary between runs, and models or providers may change over time.
- Models may not support the same settings.
- Failed trials are lost from comparisons, which can favor models that follow formats.
- Recovered trials are not fresh. Excluding them by default is correct.

**Proposed evaluation within $5**

A trial needs roughly 27,000 input tokens, assuming four long arguments and four characters per token, and at most 14,000 output tokens. Three dollars over ten trials allows $0.30 each.

| Average price per million tokens, input / output | One pass | Every role retried |
|---|---|---|
| $0.30 / $1.50 | $0.03 | $0.06 |
| $1 / $5 | $0.10 | $0.19 |
| $2 / $10 | $0.19 | $0.39 |

1. **Development key, $1:** test each candidate with one advocate and one judge prompt. Drop models that fail the format. Fix the settings afterwards.
2. **Hosted key, $3:** five fresh trials for each version, alternating between them, with one unchanged snapshot. Use one of the seven models for Version 1.
3. **Report counts, not significance:** each judge's verdicts, format failures, retries, time and cost. Include failed trials.
4. **The owner scores a sample** with the checklist in section 12 of the specification, without seeing the version where possible.
5. **Keep $1 in reserve.**

If reasoning models need a higher output limit, recalculate before approving them.

## 11. Course compliance

| Requirement | Assessment |
|---|---|
| Public repository | Met. The public copy is one turn behind |
| Versioned specification and context file | Met, and maintained |
| Commit before each agent run | Met from Turn 1. Run 0A is an openly recorded exception |
| Meaningful commit messages | Met. Six timestamps are shared by several commits, so some work was committed in batches |
| Requirement-to-test traceability | Strong |
| Recorded customer decisions | Present; approval status is unclear (A7-19) |
| Independent human verification | **Weak (A7-18)** |
| Deployed application | Partial: an early preview without the main features |

**Could a fresh agent continue?** Yes. `CLAUDE.md`, the specification and the guides are enough. The main obstacles are the unclear approvals and the 647-line log.

## 12. Production readiness

| Topic | State | Needed before |
|---|---|---|
| Budget guard and accounting | Missing | First paid call, even locally |
| Database timeouts, reconciliation fixes | Missing | First paid call |
| Always-on host | Undecided. The free plan sleeps, and its database expires after 30 days | Hosted trials |
| Managed PostgreSQL and backups | None. Restore tested locally only | Hosted trials |
| Separate database accounts | Missing, shown to work | Hosted trials |
| Migrations | Manual. Render can run them before a deployment | Hosted trials |
| Secrets | Planned as environment settings; no key exists yet | First paid call |
| Private case files | No installation method, and permission still open | Hosted trials with the real case |
| HTTPS and cookie | Suitable | Check at the host |
| Proxy and sign-in limit | Defective (A7-08) | Hosted sign-in |
| Shutdown | Too short (A7-12) | Hosted paid trials |
| Health and readiness | Health is liveness only; `/api/storage` shows readiness | Can wait |
| Logging and monitoring | Basic logs, no alerts | Can wait; check manually during trials |
| Deployment checks | Smoke test exists; needs a hosted version | Final release |

## 13. Remaining features and gaps

### Product and frontend

The audit walked through the built app with the real case, a fake model and a throwaway database, at 1280 px and 375 px. Sign-in, progress, completion, recovery, an unknown outcome, history, sign-out and signing back in worked. No sideways scrolling was seen at 375 px. After sign-out the history answered 401.

- **Clear:** simulated labels, equal judges, failure explanations, provenance of reused arguments.
- **Weak:** finding the setup (A7-16) and knowing what to do after a trial (A7-17).
- **Accessibility:** automated component checks passed. The browser scans in the log were not repeated.

### A7-09 High: the person cannot give a judgment
- **Evidence:** the page says "The final judgment is yours", but no control, endpoint or store method exists. Only the table does.
- **Impact:** the product's central promise and its definition of done are unmet.
- **Fix:** build the optional **Your judgment** section with nothing preselected, after the three verdicts.
- **Effort:** M. **When:** not a technical blocker for Turn 8, but it should be the next product feature.

### A7-10 Medium: an old snapshot cannot be run again
- **Evidence:** `execution.py:104-108` compares the stored snapshot with today's code and refuses any difference. Changing one prompt sentence made a queued trial fail without a call.
- **Impact:** after any prompt change, no earlier trial can be rerun. FR-13 and AC-22 expect the original snapshot to be used.
- **Fix, owner's choice:** build requests from the stored snapshot, or block reruns of older versions with a clear reason. Blocking is cheaper and probably enough if prompts are frozen before live trials, but AC-22 would then need an approved change.
- **Effort:** S to block, M to rebuild. **When:** decide before live trials.

### A7-23 Medium: planned features not started
- **Evidence:** no endpoint or screen exists for rerun, comparison, protocol and ledger exports, or publication (FR-13, 14, 16, 20).
- **Impact:** four promised features are missing. They need stored trials, not real models, so they can be built offline.
- **Effort:** L in total. **When:** after Turn 8, or in parallel if time is short.

**Decisions only the owner can make:** hosting plan, the seven models and their settings, permission to show the case, and the exact deadline.

## 14. Prioritized remediation backlog

| Priority | Findings | Work | Effort |
|---|---|---|---|
| 1. Before Turn 8 | A7-01, 02, 03, 13, 15 | Safe metadata, database timeouts, reconciliation, late replies, with regression tests | M |
| 1. Before Turn 8 | A7-14 (CI), 18, 19 | Offline CI, decision statuses, the owner's own review note | S to M |
| 2. Before the first paid call | A7-07, 06, 04, 05, 21, 27 | Call records, budget, retry policy, truncation, routing | L |
| 3. Next product work | A7-09, 17, 16 | Human judgment, trial page, setup link | M |
| 4. Before hosted sign-in and trials | A7-08, 11, 12, 24, 28 | Sign-in limit, accounts, shutdown, headers | M |
| 5. Planned features | A7-10, 20, 23 | Rerun, comparison, exports, publication | L |
| 6. As convenient | A7-14 (browser), 22, 25, 26 | Browser journey, smaller modules, wording | M |

## 15. Revised development roadmap

Each turn still needs its own approval.

| Turn | Scope | Gate |
|---|---|---|
| 7.5 | Priority 1 hardening and CI | The audit's failure cases become passing regression tests |
| 8a | Call records, adapter, budget guard and retry policy, tested offline against recorded response shapes | AC-27 passes; no key needed |
| 8b | Model probes with the $1 key | Owner approves models, settings and spending |
| 9 | Human judgment and trial page improvements | AC-15 |
| 10 | Hosting, accounts, backups, sign-in limit, shutdown | AC-20 (storage part) |
| 11 | Comparison, exports, rerun, publication | AC-13, 14, 16, 25 |
| 12 | Ten live trials, owner's evaluation, final checks | AC-19, 20, 21 |

**If the deadline is close,** keep 7.5, 8a, 8b, 9, 10 and a smaller 12. Reduce turn 11 to the JSON exports and a simple comparison. Dropping any required feature needs an owner decision.

## 16. Final recommendation

**Do not proceed with Turn 8 in its current form.** Approve a short Turn 7.5 first, then 8a without spending. Decide on 8b after seeing the budget guard refuse an over-limit trial.

The architecture does not need to change. The remaining risk lies in how it meets real providers, real hosting and a real person's judgment, and none of those has been tested yet.

## Appendix: method

- **Read:** the specification, context file, all project documents, the backend source and migrations, the main frontend source, the main test suites, deployment files, and the course pack (locally only).
- **Fault tests, outside the repository:** false interruption, late replies, bad metadata, rate limits, paused database, stopped container, proxy headers, restricted database account, malformed replies, stopped reconciliation loop.
- **External facts:** OpenRouter's documentation on errors, limits, reasoning tokens and provider routing, and Render's on deployments and free plans, read on 28 December 2026.
- **Live site:** read-only requests to public addresses.
