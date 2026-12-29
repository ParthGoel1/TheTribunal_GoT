# Verification log

Entries record only what was actually done and observed. Times are IST.

## Run 0A: initial planning (24 December 2026, before 14:31)

- **Pre-run commit:** none. This run occurred before the repository was initialized, so the commit-before-every-run rule was not met for it. This is recorded as an exception and is not backdated.
- **Task:** review the planning documents and asset pack, inspect the environment, and propose the first eight turns without writing application code.
- **Changed project files:** none.
- **Observed environment:** no Git repository; Python 3.12 available with 3.14 as default; Node 26; PostgreSQL 15 running locally but not on PATH; Docker installed but not running; no OpenRouter key in the agent's shell.
- **Source asset:** course pack `.docx`, SHA-256 `d3e4d486cb9e06a751cda38d5153975ec6bbb15522809c1d8783901e3bb3d916`. It was read locally; all seven profiles and the charge sheet were present.
- **Outcome:** plan proposed, then approved by the owner with decisions DEC-01 to DEC-11.

## Run 0B: repository baseline (24 December 2026, started about 14:31)

- **Scope:** NFR-08, AC-21 (part). Initialize Git, exclude restricted files, record decisions, make the baseline commit.
- **Pre-run commit:** none possible; this run creates the first commit. The planning documents as received were edited before that commit, so their earlier text is not in Git history.
- **Changed paths:** `.gitignore`, `spec.md`, `CLAUDE.md`, `README.md`, `docs/decisions.md`, `docs/verification.md`.
- **Checks:** `.gitignore` was created before anything was staged; staged file names and content were checked for restricted assets and credentials before committing.
- **Result commit:** the repository's root commit (`git rev-list --max-parents=0 HEAD`). A commit cannot contain its own hash.
- **Not done:** no application code, tests, live inference, spending or deployment.
- **Afterwards:** baseline commit `01315d4` was pushed unchanged to the public repository with owner approval. Every later commit was still local when this was rechecked during Turn 3.
- **Review status:** reviewed by the owner, who then approved Turn 1.

## Turn 1: deployable skeleton (24 December 2026, started 14:38)

- **Scope:** FR-17 (part), NFR-02 (part), NFR-05 (part), NFR-06, NFR-08. No acceptance criterion is fully met by this turn; it lays groundwork for AC-19 to AC-21.
- **Pre-run commit:** `01315d4616c080dd36dbc70355012c636c823b5f`, clean tree.
- **Task summary:** build a health endpoint independent of PostgreSQL and OpenRouter, a minimal React shell with loading, healthy and error states, and a multi-stage single-origin container; compare hosting without buying or deploying; refer to the course instructor by role; use a repository-local noreply identity; commit locally without pushing.

### Runtime and dependency versions observed

| Area | Versions |
|---|---|
| Python | 3.12.16 locally and in the image |
| Node.js | 26.8.2 locally; 26.15.1 in the build image |
| Backend | FastAPI 0.168.4, Starlette 1.11.2, Pydantic 2.14.4, Uvicorn 0.58.0 |
| Backend tools | pytest 9.2.0, httpx2 2.18.2, Ruff 0.17.8, uv 0.13.10 |
| Frontend | React 19.3.1, Vite 8.4.6, TypeScript 7.1.2 |
| Frontend tests | Vitest 5.1.2, Testing Library 16.3.3, jsdom 31.3.0 |
| Docker | Engine 29.10.2, linux/aarch64 |

Exact resolved versions are locked in `backend/uv.lock` and `frontend/package-lock.json`.

### Test-first evidence

| Behavior | RED observed | GREEN observed |
|---|---|---|
| Health endpoint | 3 failed: route returned 404 | 3 passed |
| App shell states | 7 failed: no status, alert or retry button | 7 passed |
| Single-origin serving | 9 not passing (1 failed, 8 setup errors): `create_app` had no `static_dir` option | 12 backend tests passed in total |

Tests and implementation were committed together, so the RED results are recorded here rather than as separate commits.

### Other checks

| Check | Result |
|---|---|
| `./scripts/smoke_container.sh` | Passed: health, root page, client route, unknown API route (404), built JavaScript, non-root user |
| Image contents | Only backend code, dependencies and the built frontend; no `.docx` or `.env` files found |
| Browser, development servers | With the API stopped, the error state appeared; after starting it, **Try again** led to the healthy state |
| Browser, container at 375 px wide | Healthy state displayed; no console errors |
| `npm audit` | 0 vulnerabilities reported |
| Lint, format, type check, production build | Passed |

### Result commits

- `6d636f0` instructor wording, repository location and commit identity
- `49b41ba` health endpoint
- `5973a67` frontend shell
- `4b0c813` single-origin container
- The commit containing this entry: hosting research and evidence

### Limitations

- The container was tested on ARM only; hosts commonly use x86-64.
- Base image tags are not pinned by digest, so rebuilds can pick up newer patch releases.
- Health reports liveness only, not database or model readiness.
- There is no CI or automated browser test yet. Browser checks were manual.
- The instructor's name remains in already published commit `01315d4`.

- **Not done:** no push, deployment, purchase, live inference or Turn 2 work.
- **Review status:** followed by the design foundations below.

## Turn 1, continued: design foundations (24 December 2026, started 14:45)

- **Scope:** NFR-05 (part), NFR-06; groundwork for FR-11, FR-15 and AC-19.
- **Pre-run commit:** `e784fd1`, clean tree.
- **Task summary:** use Claude Design to set the visual direction, establish tokens and foundational components, and apply them only to the shell and health states. No screens that depend on unfinished backend work.
- **Added versions:** `@fontsource/alegreya` and `@fontsource/alegreya-sans` 5.3.1, `axe-core` 4.14.1 (development only).

### Test-first evidence

| Behavior | RED observed | GREEN observed |
|---|---|---|
| Human-judgment message and focus after retry | 2 failed | 2 passed |
| Token contrast and side balance | 10 failed, but see the note | 10 passed |
| Automated accessibility in three states | Passed before and after; a regression guard, not test-first | 3 passed |

**Note:** the first token RED was not valid evidence. Vitest blanks CSS by default, so those tests would have failed whatever the tokens were. After fixing the configuration, they were rerun against empty tokens (10 failed), deliberately weakened colors (4 failed) and the real tokens (10 passed).

### Final results

| Check | Result |
|---|---|
| Frontend tests | 22 passed |
| Backend tests | 12 passed |
| Type check and production build | Passed |
| Container smoke test with the new build | Passed |
| axe-core in a real browser, including contrast | No violations: healthy state at 1280 px (container) and error state at 375 px (development server) |
| Narrow layout | No horizontal scrolling at 320 px |
| Keyboard | Retry button reachable with a visible outline; focus stays in the panel after retry |
| Font loading | Fonts loaded from the application's own origin |

### Result commits

- `2d99d7f` design tokens, components and restyled shell
- The commit containing this entry: design documentation and evidence

### Limitations

- Automated accessibility checks do not replace testing with a screen reader, which has not been done.
- Reduced motion is implemented but was not exercised in a browser.
- The canvas was reviewed through a local rendering of its design files, not in the canvas editor.
- The argument and judgment layouts are design sketches only.

- **Not done:** no push, deployment, purchase, live inference or Turn 2 work.
- **Pending:** screen-reader and reduced-motion verification. Complete accessibility compliance is not claimed.
- **Review status:** visual direction and foundations accepted by the owner on 24 December 2026. The owner asked to keep the note above about the invalid token RED, as an example of finding and correcting inadequate verification.

## Turn 2: case assets, snapshots and briefing (24 December 2026, started 14:51)

- **Scope:** FR-01, FR-18 (part), NFR-02 (part), NFR-05 (part); AC-01, AC-22 (part).
- **Pre-run commit:** `8a95b10f1d94bf600abe2c650e32d707f3ef382e`, clean tree.
- **Task summary:** confirm font licensing; extract and verify the complete pack privately with wording preserved; validate the charge sheet and seven profiles; build content-addressed snapshots, `GET /api/case` and the briefing page with explicit missing and error states; use synthetic fixtures. No database, inference or deployment.

### Font licensing

Alegreya and Alegreya Sans use the SIL Open Font License 1.1, and neither declares a Reserved Font Name. Their licenses had not been shipped with the app, and the production build also dropped React's MIT notice. All three texts are now served at `/licenses/third-party.txt` and linked in the footer.

### Test-first evidence

| Behavior | RED observed | GREEN observed |
|---|---|---|
| Font credit and license link | 1 failed | Passed |
| Asset loading and validation | Collection error: module did not exist | 18 passed |
| Extraction from a synthetic document | Collection error: module did not exist | 5 passed |
| Snapshots | Collection error: module did not exist | 11 passed |
| Case API | 9 failed: no such configuration or endpoint | 9 passed |
| Briefing page | 13 failed against an empty component | 13 passed |

A collection error shows only that the module was absent, not that each test fails for its own reason. One further app test (the case loads only after a healthy check) was written with the implementation, not before it.

### Real asset verification

| Check | Result |
|---|---|
| Source SHA-256 | `d3e4d486…bb3d916`, as recorded in run 0A |
| Extracted assets | Pack guide, charge sheet, seven profiles and sources |
| Completeness | An independent reading by macOS `textutil` and the extracted assets matched on all 18,813 non-whitespace characters, in order. The only omission was the repeated "continued" page header. |
| Repeat extraction | Same hashes |
| Case snapshot | `8202a75bb75ee2bb9e1d1d1b55aa6f66eaa2181cd293fb88ce863b94509fa8bf` |
| Displayed text | All 212 strings from the charge sheet and profiles were present on the page |

### Final results

| Check | Result |
|---|---|
| Backend tests | 56 passed, including one that runs only where the private assets are installed |
| Frontend tests | 37 passed |
| Lint, format, type check and build | Passed |
| Container smoke test | Passed; without assets the case returns 503, and the image holds no private files |
| Browser, assets mounted read-only | Briefing shown; judges equal at 355 px each and sides equal at 544 px each (1280 px window) |
| Browser, no assets | Clear "aren't installed" message with **Try again** |
| axe-core in the browser, including contrast | No violations at 1280 px with all profiles open, or at 375 px |
| Narrow layout | No horizontal scrolling at 320 px with all profiles open |
| Restricted text in tracked files | No Turn 2 file shares a run of seven or more words with the pack. One seven-word phrase in the output contract of `spec.md` does, and has been public since the baseline. |

### Result commits

- `33d6fc3` docs(web): ship third-party licenses and credit the fonts
- `3ab8ad8` feat(case): validate private case assets against recorded hashes
- `fb395e4` feat(case): extract the private course pack into verified assets
- `5446b14` feat(case): add immutable content-addressed snapshots
- `0fe13d7` feat(case): serve and display the case briefing
- The commit containing this entry: documentation and evidence

### Limitations

- The completeness comparison ignores whitespace, so spacing differences would not be detected.
- `GET /api/case` has no sign-in. A server holding the real assets must stay private until access control or redistribution permission exists.
- Files are re-read and hashed on every request; acceptable at this size.
- The altered-file state was tested automatically but not viewed in a browser.
- Snapshots are not stored yet and do not include templates, schemas or settings.
- **Pending:** screen-reader and reduced-motion verification.

- **Not done:** no push, deployment, purchase, live inference or Turn 3 work.
- **Review status:** accepted by the owner, who then approved Turn 3.

## Turn 3: output contracts, model rules and trial setup (24 December 2026, started 15:11)

- **Scope:** FR-02, FR-03, FR-07 (structural part), NFR-05 (part); AC-02, AC-03 and AC-08 at the level of validation, before any trial exists.
- **Pre-run commit:** `b9dfff594db488519678a32a1b94de956d4b519d`, clean tree.
- **Task summary:** strict Pydantic contracts for advocates and judges, a defined word count tested at 119, 120 and 121 words, structured errors for later retries, structural checks kept separate from semantic evaluation, seven-role model rules, and a setup form that validates in the browser and on the server. Synthetic models only; trials disabled. No OpenRouter, database or orchestration.

### What has been published

The owner asked for wording that calls the baseline published to be corrected, on the understanding that nothing had been pushed. The remote was checked read-only at the start of this turn:

- `git ls-remote origin` returned `01315d4616c080dd36dbc70355012c636c823b5f` for `main`.
- GitHub reported the repository as public, containing that one commit.
- The local reflog records `update by push`.

The baseline is therefore published, and the record was kept. Run 0B now also states that all later commits are local.

### Test-first evidence

Permissive placeholders were written first, so tests failed on behavior rather than on a missing module.

| Behavior | RED observed | GREEN observed |
|---|---|---|
| Output contracts and word count | 194 failed, 2 passed | 198 passed |
| Model rules, model list and check endpoint | 52 failed, 5 passed | 57 passed |
| Browser configuration rules and setup form | 31 failed, 3 passed | 34 passed |

- Tests that passed at RED expected a result the placeholder also gave, such as "no problems" for a valid setup.
- The 14 form tests all failed at the same first step, because the placeholder showed nothing. That is weaker evidence than a separate failure for each behavior.
- The first contract implementation left 42 tests failing. Pydantic counts only the list items that passed, so one blank argument out of three was also reported as a wrong count. That would have misled a retry. Counts now come from the response itself, and two tests were added for it. They were written with the fix, not before it.
- The control-border contrast test and the smoke-test line for `/api/models` were also written with the code.

### Final results

| Check | Result |
|---|---|
| Backend tests | 311 passed |
| Frontend tests | 72 passed |
| Shared configuration cases | The same 20 cases pass in the Python and TypeScript validators |
| Lint, format, type check and build | Passed |
| Container smoke test | Passed, including `/api/models` labeled synthetic |
| Browser, Version 1 | Server confirmed the setup; **Start trial** disabled |
| Browser, Version 2 with a repeated model | Both roles marked, focus on the first, and no request sent |
| axe-core in the browser, including contrast | No violations at 1280 px with errors showing |
| Narrow layout | No horizontal scrolling at 320 px; setup controls at least 44 px high |
| Restricted text in tracked files | The first draft of `contracts.md`, in the local contracts commit, shared one seven-word run of generic labels with the pack across two table cells. It was reworded. Only the known phrase in `spec.md` remains. |

### Result commits

- `45c33ba` feat(contracts): validate advocate and judge output strictly
- `3c3f3a3` feat(models): validate one-model and seven-model configurations
- `a9a053d` feat(setup): choose and check a trial configuration
- The commit containing this entry: documentation and evidence

### Limitations

- Passing a contract shows shape only, not accuracy, fairness or sound reasoning. See [contracts.md](contracts.md).
- No model has produced output against these contracts. Structured-output compatibility is unknown until Turn 8.
- The rules exist in Python and TypeScript. Shared cases reduce the risk of drift but cannot rule it out; the server decides.
- Two real IDs for the same underlying model would not be detected. The approved list must be reviewed for this in Turn 8.
- Snapshots do not include the output contracts yet; that belongs with the prompts in Turn 4.
- The setup form was not scanned with axe at phone width in a browser.
- **Pending:** screen-reader and reduced-motion verification.

- **Not done:** no push, deployment, purchase, live inference, database or Turn 4 work.
- **Review status:** the owner approved Turn 4 when asked to accept Turn 3 and start it.

## Early preview deployment (checked 28 December 2026, 09:16)

- **Scope:** FR-17 (part), NFR-06 (part). An early preview, not the finished submission.
- **Publication:** with owner approval, `main` was pushed from `01315d4` to `f9c4dff` (24 December 2026, 16:10), without rewriting history. This supersedes earlier notes that later commits were local.
- **Deployment:** the owner created the Render service. The agent checked only the public address, https://tribunal-6rzy.onrender.com, and has not seen the Render account or its plan.
- **Pre-run commit:** `f9c4dff`, clean tree and equal to the remote.

| Check on the live site | Result |
|---|---|
| `GET /api/health` | 200 over HTTPS; plain HTTP redirects to HTTPS |
| `GET /api/case` | 503, case files not installed, as intended |
| `GET /api/models` | 200, labeled synthetic |
| `POST /api/configuration-checks` with no roles | Every missing role reported |
| `POST /api/trials` | 405; no such feature exists |
| Page, client route and licenses | Served; the script file name matches the local build |
| Browser | Service running; Versions 1 and 2 both confirmed by the server; **Start trial** disabled |
| Third-party requests by the page | None |
| Horizontal scrolling | None at 784 px |

- **Limitations:** wake-up time after sleeping was not measured. The browser console shows one error for the expected 503. FastAPI's `/docs` and `/openapi.json` are public.
- **Not done:** no case files uploaded, no database, keys or live inference.
- **Later push:** the owner approved pushing `ba704d8`, which records this deployment.
- **Review status:** the owner went on to approve Turn 4.

## Turn 4: prompts, seven-role pipeline and sample results (28 December 2026, started 09:20)

- **Scope:** FR-05, FR-06, FR-08 (part), FR-09 (part), FR-11 (part), FR-18 (part); AC-04, AC-06, AC-07, AC-10 (part), AC-22 (part).
- **Pre-run commit:** `ba704d8cb152089c4631e9a623b0fe988e1677db`, clean tree and equal to the remote.
- **Task prompt:** "Do step 4, then stop: Turn 4: prompts and seven-role pipeline with a fake model, results view on labelled fake data".
- **Excluded:** OpenRouter, retries, recovery, storage, progress updates and starting real trials.

### Test-first evidence

Permissive placeholders were used again, so failures came from missing behavior.

| Behavior | RED observed | GREEN observed |
|---|---|---|
| Prompts | 25 failed | 25 passed |
| Pipeline | 19 failed | 19 passed |
| Trial snapshots and sample endpoint | 7 failed | Passed |
| Results view and sample button | 22 failed | Passed |
| Unique region names on the whole page | 1 failed (`landmark-unique`) | Passed |

- Two tests passed before their feature existed, because an absent feature also satisfies them: no sample endpoint with real models, and no sample button beside real models.
- The test of official wording in the prompts, and the smoke-test line for the sample run, were written with the code.
- The region-name problem was found by scanning the running page. Component tests had missed it because each part was tested alone.

### Acceptance checks, with a fake client

| ID | Evidence |
|---|---|
| AC-04 | Both versions produce identical prompts, schemas and settings; only the model differs |
| AC-06 | Exactly four advocate requests, each with the same charge sheet and its own profile, and no other advocate's output |
| AC-07 | No judge starts before all four arguments are valid; each gets all four and its own profile, and nothing from another judge; injected closing tags and orders stay inside the JSON data |
| AC-10 (part) | Seven results and three separate verdicts, with no combined field. A failed role gives a failed trial, never a default verdict. |
| AC-22 (part) | The trial snapshot holds the case, system prompts, templates, schemas and settings, and changes when any tested part changes |

### Final results

| Check | Result |
|---|---|
| Backend tests | 364 passed, including two that need the private case files |
| Frontend tests | 96 passed |
| Lint, format, type check and build | Passed |
| Container smoke test | Passed, including a labeled sample trial |
| Browser, sample results | Judges equal at 355 px and sides equal at 544 px (1280 px window); both verdicts in the same color |
| axe-core in the browser, including contrast | No violations at 1280 px or 375 px with the case and results showing |
| Narrow layout | No horizontal scrolling at 320 px |
| Restricted text in tracked files | Only the known phrase in `spec.md` |

### Result commits

- `d4b0a8a` feat(prompts): build isolated prompts for the seven roles
- `ad4313d` feat(pipeline): run four advocates, then three independent judges
- `e49198c` feat(sample): add trial snapshots and a labelled sample run
- `cd0f0d2` feat(results): show labelled sample results for all seven roles
- `dcc7a9d` fix(results): name result regions uniquely and match heading styles
- The commit containing this entry: documentation and evidence

### Limitations

- No real model has seen these prompts. Whether models follow them, including the rule against obeying injected text, is unknown until live checks. Delimiting reduces that risk but doesn't remove it.
- The settings (temperature 0.7, 2,000 output tokens, 90 seconds, four requests at once) are provisional. Reasoning models may need a higher output limit.
- Each role gets one attempt. Retries and recovery arrive in Turn 6.
- An invalid reply's original text is dropped; only its issues are kept. Storage must keep the original from Turn 5.
- Failed and partial trials exist in the pipeline but have no screen until Turn 6.
- A final heading-size change was checked by the build and tests, but not viewed in a browser.
- **Pending:** screen-reader and reduced-motion verification.

- **Not done:** no push, deployment, purchase, live inference, database or Turn 5 work.
- **Later push and deployment:** the owner approved the push, and `main` moved from `ba704d8` to `cc2c419`. The live preview served the new version within about 40 seconds. Checked there on 28 December 2026: health 200; case 503, as intended; one-model sample completed; in a browser, a seven-model sample showed seven cards tagged **Sample** with **Start trial** disabled. The heading-size change was also viewed there.
- **Review status:** accepted by the owner, including DEC-21 to DEC-23, together with approval to start Turn 5 locally.

## Turn 5: PostgreSQL persistence (28 December 2026, started 09:31)

- **Scope:** FR-04, FR-08 (part), FR-09, FR-10 (part), FR-18, FR-19 (part); AC-05 (storage part), AC-11 (storage part), AC-22, AC-24 (part).
- **Pre-run commit:** the commit that adds this entry, made on top of `cc2c419` before any Turn 5 code.
- **Task summary:** store trials, role executions and individual model call attempts in PostgreSQL; add persistent reviewer identities independent of sessions; keep immutable snapshots; block overlapping trials per reviewer in the database; use Alembic migrations; test against a real isolated PostgreSQL; keep samples and the live preview working without a database.
- **Excluded by the owner:** live OpenRouter calls, paid hosting or databases, deploying private course material, pushing implementation commits before review, and Turn 6 (retry policy, reconciliation, crash recovery). Full sign-in stays in Turn 7.

### Test-first evidence

Tests ran against real PostgreSQL 17.12 in a disposable container, with a new database for each test.

| Behavior | RED observed | GREEN observed |
|---|---|---|
| Database rules, using plain SQL on bare tables without constraints | 46 failed, 5 passed | 51 passed |
| Trial store, against an empty placeholder | 26 failed, 1 passed | 27 passed |
| Null characters in replies | 13 failed | 13 passed, plus one store test |
| Storage status endpoint | 4 failed, 3 passed | 7 passed |
| Storage message in the interface | 6 failed | 6 passed |

- The tests that passed at RED describe things already true, such as primary keys, or that samples work without a database.
- Two expectations in the database-rule tests changed during GREEN. PostgreSQL still refused the change, but a trigger did so before the expected constraint.
- The store test for null characters and the smoke-test additions were written with the code. The six interface tests all failed on a placeholder that made no request.

### Requirement coverage

| Requested test | Where |
|---|---|
| Migrations and constraints | `test_schema.py` |
| Unique identifiers, reviewer ownership, isolation between reviewers | `test_schema.py`, `test_store.py` |
| Valid and invalid state changes | `test_schema.py`, `test_store.py` |
| Simultaneous and duplicate starts | Eight simultaneous starts gave one trial and seven refusals naming it |
| Snapshot and model configuration immutability | `test_schema.py`, `test_store.py` |
| Completed outputs preserved, several attempts per role | `test_schema.py`, `test_store.py` |
| Rollback | Failures injected midway through a start and a save |
| Restart | New connections in tests, and the crash check below |
| No duplicate execution records | Six simultaneous attempts for one role recorded one |
| Samples without a database | `test_storage_api.py`, smoke test |

### Final results

| Check | Result |
|---|---|
| Backend tests | 463 passed |
| Frontend tests | 102 passed |
| Lint, format, type check, build, `npm audit` | Passed; 0 vulnerabilities |
| Container smoke test | Passed: no database, not migrated, migrated with the shipped image, and database stopped |
| Crash check | With the private case, a trial had one accepted result and one pending call when PostgreSQL was killed. After its own recovery, a new process read the trial and result, and a repeat of the pending call was refused. |
| README database steps | Followed as written |
| Browser | "Trial storage is ready" with a database; a clear error and working samples with it stopped |
| axe-core in the browser | No violations at 1280 px (ready) or 375 px (unavailable) |
| Password in logs | Not found in the app container's log |
| Restricted text in tracked files | Only the known phrase in `spec.md` |

The first attempt at the crash check failed because of a mistake in the check script, not the app; it was corrected and repeated. The local database, which held a copy of the private case, was deleted afterwards.

### Result commits

- `033c7f8` docs: record the Turn 4 deployment and start Turn 5
- `86e84d5` feat(db): add trial records with rules PostgreSQL enforces
- `6eda8fc` fix(contracts): reject null characters PostgreSQL cannot store
- `2cb9c78` feat(store): save trials, attempts and results as whole transactions
- `a962712` feat(storage): report database status and keep working without one
- The commit containing this entry: documentation and evidence (finished 09:41)

### Limitations

- The pipeline and the store are not connected yet. AC-05, AC-11 and AC-24 are met only for storage.
- The global limit of one paid trial is not enforced (DEC-24).
- Unrecovered failure cases are listed in [database.md](database.md).
- Whether a recovered argument truly matches its source trial is not checked by the database yet; that comes with recovery in Turn 6.
- The roadmap's cost and provenance fields in the results view were not built. The owner's Turn 5 scope limits user-facing features, and samples have no cost. They fit Turn 7, when stored trials reach the interface.
- The application would use the database owner's account; a more limited account is a hosting task.
- Tested on PostgreSQL 17 only.
- **Pending:** screen-reader and reduced-motion verification.

- **Not done:** no push, deployment, purchase, live inference or Turn 6 work.
- **Review status:** accepted by the owner on 28 December 2026, including DEC-24 to DEC-29 with clarifications (DEC-30), together with approval to push the Turn 5 commits and start Turn 6 locally.

## Turn 6: retries, recovery and reconciliation (28 December 2026, started 09:44)

- **Scope:** FR-04, FR-06, FR-08 to FR-11 (part), FR-14 (part), FR-19 (part), NFR-01, NFR-03 (part); AC-05 (part), AC-09, AC-11 (part), AC-17 (part), AC-18, AC-23, AC-24.
- **Pre-run commit:** the commit that adds this entry, made on top of `8945ab7` before any Turn 6 code.
- **Task summary:** run the seven-role pipeline against PostgreSQL; save every attempt before its call; retry a failed role at most once with the same model and safe feedback; never repeat a call with an unknown outcome; save a received reply again rather than ask again; reuse earlier arguments only when the reviewer opted in, with full provenance; reconcile interrupted trials at startup; enforce one active paid trial across all reviewers; keep incompatible reply text reversibly; and show progress, failures and recovery on labeled sample data.
- **Excluded by the owner:** live OpenRouter calls, paid hosting or databases, deploying private course material, pushing Turn 6 implementation commits, and Turn 7.

### Turn 5 push and live check

- Before the push, every file version in `cc2c419..8945ab7` was compared with the private case text (seven-word phrases) and searched for keys, passwords and email addresses. The only shared phrase was the known one in `spec.md`; the only matches for passwords were local placeholders and test values.
- `main` moved from `cc2c419` to `8945ab7`. The Turn 6 checkpoint `d0c5748` was not pushed.
- The preview served the new version within about 45 seconds. Checked there: health 200; case 503, as intended; storage `not_configured`; one-model sample completed with seven roles; and in a browser, the message that trials can't be saved without a database.
- Baseline before Turn 6 code: 463 backend tests, 102 frontend tests and the container smoke test passed.

### Test-first evidence

Database tests ran against real PostgreSQL 17 in disposable containers; the model was always a fake.

| Behavior | RED observed | GREEN observed |
|---|---|---|
| Database rules for retries, saved replies, reuse and the paid limit, in plain SQL | 15 failed, 54 passed (50 of them from Turn 5) | 69 passed |
| Store: replies, exact originals, repeats, reuse, paid limit, claims, settling | 34 failed, 2 passed | Passed |
| Pipeline, retry prompt and snapshot | 20 failed, 47 passed | 67 passed |
| Stored execution with injected storage failures | 32 failed | 32 passed |
| Killed app, killed database, restart | 3 failed, 1 passed | 4 passed |
| Sample states | 9 failed, 7 passed | 16 passed |
| Results view and sample choice | 18 failed, 102 passed | 120 passed |

- New modules had placeholders at RED, so tests failed on missing behavior rather than missing names. At the stored-execution RED, the runner did nothing.
- Tests that already passed at RED describe rules from Turn 5, or states that an absent feature also satisfies.
- **Existing tests changed on purpose:** a timeout and an unexpected error are now `uncertain`, not `failed` (DEC-31); a role that fails now shows two attempts; the fake client returns a `Reply`; a trial result also has an error category; the expected migration is `0002`; and two form tests count only model choices, because the form gained a sample choice. No assertion in the Turn 5 store tests changed.
- Written with the code, not before it: the smoke-test additions, the wording for a missing result after an unknown outcome, and the clear error when no database connection is free (not tested).

### Requirement coverage

| Requested test | Where and what |
|---|---|
| Selective retries, successful outputs preserved | `test_pipeline.py`, `test_execution.py`: only the failed role is asked again, once |
| Judges wait for four arguments | Both files, and refused by PostgreSQL in `test_schema.py` |
| Concurrent roles and trials | Four advocates at once; four reviewers' trials at once made exactly 28 calls |
| No duplicate calls | Four runners for one trial made seven calls; a started or finished trial is never run again |
| Persistence failure before a call | Nothing was sent |
| Persistence failure after a call | Each kind of save failed twice, both unsaved and saved without confirmation; the save was repeated, never the call |
| Application crash | A separate process was killed with three calls in progress; the restarted app settled the trial and kept the saved argument |
| Database crash | A PostgreSQL container was killed between a call and its save: the trial still completed with seven calls. After a longer outage, the trial was settled once the database returned |
| Deployment overlap | A newly started app left another live process's trial alone |
| Incompatible reuse refused | Other reviewer, changed profile, other model, other role, failed source, source that itself reused an argument, no permission, and judgments |
| Reviewer and paid limits | Six simultaneous paid starts by six reviewers gave one trial; the refusals don't name it |
| Immutable history | `test_schema.py`, `test_recovery_schema.py` |
| Preview without a database | `test_storage_api.py`, `test_crash.py`, smoke test |

### Final results

| Check | Result |
|---|---|
| Backend tests | 573 passed, run as five parallel groups |
| Frontend tests | 120 passed |
| Lint, format, type check, build, `npm audit` | Passed; 0 vulnerabilities |
| Container smoke test | Passed (23 checks), including all seven samples and an interrupted trial settled after a restart |
| Browser, all seven samples | axe-core with contrast: no violations at 1280, 375 or 320 px; no horizontal scrolling; judges equal at 355 px |
| Backup and restore | Three stored sample trials (24 attempts) restored into a new database with identical contents and working protections |
| Restricted text and secrets in the new commits | Only the known phrase in `spec.md` and local placeholder passwords |

One mistake was in a check, not the app: the first smoke test for an interrupted trial never created the trial, because its script did not reach the container. It was corrected and passed.

### Result commits

- `d0c5748` docs: record Turn 5 approval and start Turn 6
- `2e81463` feat(db): bound retries, check reused arguments and limit paid trials
- `bfd6604` feat(store): save replies first, reuse checked arguments and settle interrupted trials
- `8201db4` feat(pipeline): retry a failed role once and never repeat an unknown outcome
- `d76a3fb` feat(execution): run stored trials with every step saved to PostgreSQL
- `16b4f98` feat(reconciliation): settle interrupted trials at startup and after outages
- `d9b3a12` feat(sample): show retries, failures and reuse with labelled samples
- `5b9a167` feat(results): show progress, retries, failures and reused arguments
- `89ecea8` fix: word unknown outcomes accurately and report a full connection pool
- `2d7e5b5` test(container): cover sample states and an interrupted trial
- The commit containing this entry: documentation and evidence

`2e81463` has one line in a test that is too long for the linter; the next commit fixes it.

### Limitations

- No feature starts a stored trial yet, so AC-05 and AC-17 are met only below the API. Sign-in, the trial API and the worker are Turn 7.
- Exactly-once processing by a provider is not guaranteed. The cases are listed in [database.md](database.md).
- One timeout by an advocate, without a reusable argument, fails the whole trial (DEC-31). The 90-second limit needs review with real models.
- A reply is lost if storage stays down for about 30 seconds, or the app stops, before it is saved. Its attempt stays `uncertain`.
- Reply details that break a database rule, such as a negative token count, would stop a reply from being saved. The Turn 8 adapter must clean them.
- Budget checks before a call or a retry are not built (Turn 8). Only the number of active paid trials is limited.
- There is no comparison feature yet. The rule that excludes recovered trials exists as a query (`comparable_trials`) for it to use.
- Snapshots now include the retry rules, so arguments stored before Turn 6 are not compatible for reuse. Only test data existed.
- The backup was tested locally, not with a hosted database.
- Tested on PostgreSQL 17 only.
- **Pending:** screen-reader and reduced-motion verification.

- **Not done:** no purchase, live inference, private asset deployment or Turn 7 work.
- **Later push and deployment:** the owner approved the push, and `main` moved from `8945ab7` to `b3882aa` on 28 December 2026. The preview served the new version within about 30 seconds. Checked there: health 200; case 503, as intended; storage `not_configured`; all seven samples labeled with the expected states; and in a browser, the reused-argument sample with seven **Sample** tags, one source note and **Start trial** disabled.
- **Review status:** accepted by the owner on 28 December 2026, including DEC-31 to DEC-37, together with approval to start Turn 7 locally.

## Turn 7: sign-in, trial API, background execution and history (28 December 2026, started 10:14)

- **Scope:** FR-04, FR-08, FR-11, FR-12, FR-19, NFR-01, NFR-02, NFR-04, NFR-05, NFR-07; AC-05, AC-10 (part), AC-11 (part), AC-12, AC-17 (except budget checks), AC-18, AC-19 (part), AC-23, AC-26.
- **Pre-run commit:** the commit that adds this entry, made on top of `78ec049` before any Turn 7 code.
- **Task summary:** reviewer access codes, sessions and sign-in limits; case material only for signed-in reviewers; an API to start, watch, list and replay stored trials; trials that run apart from the request that started them; and screens for all of this, using only the fake model.
- **Excluded by the owner:** live OpenRouter calls, paid hosting or databases, deploying private course material, pushing Turn 7 implementation commits, and Turn 8.

### State confirmed before starting

- `origin/main` is `b3882aa`; `78ec049` is local only; the tree was clean. The preview answered health 200 and case 503, as intended.
- Baseline: 120 frontend tests, lint, format and the container smoke test passed. Backend: 572 passed and **1 failed** (`test_lasting_storage_failure_after_a_reply_stops_before_the_judges`). It passed in four repeats. The fault is in the test: four injected failures are shared by four simultaneous advocates, so nobody runs out of tries if each gets one. It is fixed first, in its own commit.

### Contradictions found, and how they are settled

| Found | Settled as |
|---|---|
| `GET /api/case` is public, and the smoke test expects its 503 without signing in | It requires sign-in and answers 401 first |
| Without a database the briefing worked locally | Sign-in needs the database, so the briefing now does too. Samples stay public |
| Samples avoid the real case because fake text beside it could mislead (DEC-23), but a simulated trial uses the installed case | Every stored simulated trial is labeled as simulated on the page and on each card, and its text never mentions the case |
| The free preview has no database | Nobody can sign in there; it keeps offering samples |

No blockers were found.

### Test-first evidence

Backend tests ran against real PostgreSQL 17; the model was always a fake.

| Behavior | RED observed | GREEN observed |
|---|---|---|
| Codes, sessions, sign-in limits, admin tool | 30 failed, 1 passed | 31 passed |
| Session API, closed case, cross-site requests | 31 failed, 4 passed | 35 passed |
| Trial API and background runner | 33 failed, 1 passed | Passed |
| Sign-in, trial page, history (interface) | 33 failed, 2 passed | Passed |
| Starting a trial, app shell | 28 failed, 153 passed | 181 passed |
| A bare 502 after a start counts as an unknown outcome | 1 failed | 182 passed |
| Trials in the same minute have different link names | 1 failed | 183 passed |
| The reviewer's name and sign-out sit in the page header | 1 failed, 24 passed | 183 passed |

- The last three were found by review and by the accessibility scan, after the first version was written.
- **Existing tests changed on purpose:** the case now answers 401 without sign-in; the expected migration is `0003`; and "no endpoint can start a trial" was replaced, because one now can.
- Written with the code, not before it: the smoke-test additions.
- **Development server bug found late:** Vite's proxy changed the `Host` header, so the cross-site check refused every sign-in at `localhost:5173` (observed 403). After the fix, sign-in 200, case 200, sign-out 204, and another site still 403. This was checked by hand; no automated test covers it.

### Requirement coverage

| Requirement | Where and what |
|---|---|
| AC-26, NFR-02: codes and sessions | `test_access.py`, `test_session_api.py`: hashes only, expiry, revoking, replaced codes, same history from a new session |
| FR-19, NFR-07: private data | Every endpoint outside the public list answers 401 to visitors; other people's trials look missing |
| AC-17 (except budget): starts | Simultaneous starts give one trial; repeated requests give the same trial; another reviewer gets no ID |
| AC-05, AC-12: progress and replay | `test_trial_api.py`, `TrialPage.test.tsx`: replay makes no model call |
| NFR-01, AC-18: background work | `test_worker.py`, smoke test: finishes unwatched, no double run, shutdown and restart |
| AC-23: reuse | Through the API and in the browser, with its source |
| AC-10, AC-11 (parts) | Failed and unknown outcomes stay visible; no cost is shown for simulated trials |

### Browser, end to end

Built app, real case files, fake model and a throwaway database, at `localhost` only:

- A wrong code was refused, with focus back on the field. After sign-in, scripts could not read the cookie.
- **Version 1:** a double click on **Start** gave one trial. After a reload during the run it continued. A second start led to the trial in progress. It completed with seven **Simulated** tags and three separate verdicts.
- **Version 2:** completed with seven different models.
- A failed advocate with reuse allowed gave a recovered trial that names its source. An unknown outcome failed without a repeat, and the judges were not asked. A retry showed "attempt 2 of 2" and then completed.
- After sign-out, the trial, history and case answered 401. A second reviewer saw an empty history and 404 for the first reviewer's trial.
- After signing in again, the replayed page was identical, and the stored number of calls had not changed (7, 7, 8, 4 and 9).
- Neither access code appeared in the server log.
- The judge-failure scenario was run in automated tests only.

### Final results

| Check | Result |
|---|---|
| Backend tests | 675 passed, run as eight parallel groups plus four crash tests |
| Frontend tests | 183 passed |
| Lint, format, type check, build, `npm audit` | Passed; 0 vulnerabilities |
| Container smoke test | Passed, including sign-in, an unwatched trial, a restart and an identical replay with seven calls |
| Accessibility scan | axe-core with contrast on eight page states: no violations and no horizontal scrolling at 1280, 375 or 320 px |
| Reduced motion | Verified in Chrome: spinners turn by default and none move when reduced motion is requested |
| Restricted text and secrets in the new commits | No eight-word phrase shared with the private files, and neither access code |

The first scan found one problem on every signed-in page (the reviewer's name lay outside the page regions). It was fixed before these results.

**Screen reader:** landmarks, headings and names were checked in Chrome's accessibility tree, and the live region announced each stage. VoiceOver or another real screen reader was **not** run, so this check stays open.

### Result commits

- `79f2930` docs: record Turn 6 acceptance and start Turn 7
- `0827c3d` test(execution): make the lasting storage failure certain
- `283dc72` feat(access): add reviewer codes, sessions, sign-in limits and an admin tool
- `9915147` feat(session): sign reviewers in and keep the case behind sign-in
- `144a954` feat(trials): start, watch, list and replay stored trials over the API
- `70576f0` feat(reviewer): sign in, start and watch trials, and replay them from history
- `b0f9f05` test(container): cover sign-in, an unwatched trial, a restart and its replay
- `bb81bec` fix(reviewer): keep the reviewer bar in the header and give trials distinct names
- `e597762` fix(dev): keep the browser's host so sign-in works through the dev server
- The commit containing this entry: documentation and evidence

### Limitations

- Every trial is simulated. The list has no real models, and a start is refused if one is configured before Turn 8.
- Before paid trials: a budget check, a limit on how many trials a reviewer can start, and real costs (Turn 8).
- Behind a hosting proxy, failed sign-ins of all visitors may count as one address. The setting is described in [api.md](api.md) and must be tested at the chosen host.
- Sign-in limits are kept in memory and assume one server process.
- A deployment or restart interrupts a trial that needs more than 20 seconds to finish. It is settled as failed and must be started again.
- The free preview has no database, so nobody can sign in there.
- Revoking a reviewer can't be undone with the tool. Expired sessions and old codes stay in the database as hashes.
- The application still uses the database owner account (see [database.md](database.md)).
- Safari, Firefox and real phones were not tested.
- The flaky Turn 6 test was explained by reasoning and corrected; the failure itself was not reproduced.

- **Not done:** no live inference, purchase, push, deployment or Turn 8 work.
- **Review status:** accepted by the owner on 28 December 2026, including DEC-38 to DEC-46. Pushing and Turn 8 were not approved.

## Independent audit after Turn 7 (28 December 2026)

- **Pre-run commit:** `49337ac`. **Report:** [audit-turn-7.md](audit-turn-7.md), committed as `2dba167`. No application code was changed.
- **Review status:** the owner accepted the report, the revised roadmap and the architecture on 28 December 2026, and approved Turn 7.5 only.

## Turn 7.5: reliability hardening (28 December 2026, started 11:02)

- **Pre-run commit:** the commit containing this heading, made on a clean tree at `2dba167` before any code changed.
- **Task (summary of the owner's request):** fix A7-01, 02, 03, 13 and 15, add CI (A7-14), correct the decision log (A7-19), and leave A7-18 to the owner. Reproduce each defect as a failing test first, use real PostgreSQL and fake models, and keep a remediation table. No live calls, spending, push or Turn 8A work.
- **Scope:** NFR-01, NFR-06, NFR-08; FR-08, FR-10; AC-11, AC-18, AC-24 (hardening). See [remediation-turn-7-5.md](remediation-turn-7-5.md).

### Failing first, then passing

| Finding | Before the fix | After |
|---|---|---|
| A7-01 | 43 failed, 1 passed (the control: temporary failures are repeated) | 45 passed, with one case added |
| A7-03 | 3 tests hung and were stopped after 45 seconds; 3 failed; 1 passed (a short freeze already worked) | 7 passed |
| A7-02 | 11 failed, 2 passed | 13 passed |
| A7-13 | 8 failed | 8 passed |
| A7-15 | 23 failed, 2 passed | All passed |
| A7-14, proxy | Fails when the old setting is put back in a copy | 2 passed |

- For A7-02, A7-03 and A7-15, names that did not exist yet were supplied by a temporary plugin outside the repository, so that behavior failed and not the import.
- In the A7-15 run, three tests failed because their own SQL was invalid. They were corrected together with the fix, so they are not evidence of the defect. The late-reply test is.
- One A7-15 test was removed as a duplicate of another.
- **Existing tests changed on purpose:** settling by hand now states that the calls are over (`calls_are_over=True`). Two crash tests and one API test expected settling right after a restart; they now check that the trial is left alone first. The smoke test does the same. The expected migration is `0004`.

### Final results

| Check | Result |
|---|---|
| Backend tests | 774 passed, run as eight parallel groups |
| Frontend tests | 185 passed |
| Lint, format, type check, build, lock file | Passed |
| `npm audit`, `pip-audit` | No known vulnerabilities |
| Container smoke test | Passed, including samples without a database |
| Timing-sensitive tests, 12 times each | 192 of 192 passed |
| Every CI command, in a fresh clone without private files | Passed: 772 backend tests, 2 skipped (the real case); frontend; container |

### Requirement coverage

No requirement changes its status to complete, but the evidence is stronger:

| Requirement | Change |
|---|---|
| AC-24 | From insufficiently verified to verified locally: unusual details, permanent refusals and a frozen database are now covered |
| AC-18, NFR-01 | Lost locks, cut-off runners and loop errors are covered. NFR-01 stays partial: backoff and a run deadline are missing (A7-04) |
| AC-11, FR-10 | Later costs can be recorded without double counting. Still partial until real calls (A7-07) |
| FR-09 | Finished attempts can no longer change |
| NFR-08, AC-21 | CI is prepared but has not run on GitHub; human review evidence is open (A7-18) |

### Result commits

- `4fd0638` docs: accept the Turn 7 audit and record the Turn 7.5 scope (pre-run commit)
- `953c3a1` fix(execution): keep a reply whatever its details say and stop repeating refusals
- `0db67a1` fix(db): limit every database operation, also when PostgreSQL never answers
- `aa32f34` fix(reconciliation): never end a trial whose calls may still be active
- `cfff3ab` fix(reconciliation): keep the background loop alive after unexpected errors
- `fcd70ee` feat(db): keep finished attempts unchanged and add late replies and corrections beside them
- `a61685e` ci: run tests, PostgreSQL checks, build and container smoke test on GitHub
- The commit containing this entry: decision log, documentation and evidence

### Limitations

- Anyone with a database must apply migration `0004`; until then the app reports `needs_migration`.
- After a crash or restart, a reviewer waits up to about three minutes before starting another trial.
- No browser check was made, because the interface did not change.
- The other limitations are listed for each finding in [remediation-turn-7-5.md](remediation-turn-7-5.md).

- **Not done:** no live inference, purchase, push, deployment or Turn 8A work.
- **Review status:** accepted by the owner on 28 December 2026, including DEC-48 to DEC-52, subject to the checkpoint below. Pushing the work through Turn 7.5 was approved.

## Turn 8A: offline OpenRouter integration (28 December 2026, started 11:37)

- **Pre-run commit:** the commit containing this heading, made on a clean tree at `627ba84` before any code changed.
- **Checkpoint:** Git state as reported; 774 backend tests passed again; lint and format passed. Every file version in the repository was searched: no credentials, private files or restricted text, apart from the one known seven-word phrase in `spec.md`. No material discrepancy in Turn 7.5 was found.
- **Task (summary of the owner's request):** build the OpenRouter client, model registry, call accounting, budget enforcement, retry and timeout policy, and the matching interface, entirely against simulated responses. Live execution stays off by default. No key, live call, purchase, hosted database or private case deployment, and no push of Turn 8A implementation commits.
- **Scope:** A7-04, 05, 06, 07, 21 and 27; FR-02, FR-03, FR-08, FR-10, FR-11; NFR-01 to NFR-03; AC-03, AC-09, AC-11, AC-17, AC-27.
- **Audit findings that stay open:** A7-08 to 12, 16, 17, 20, 22 to 26 and 28 (later turns), A7-18 (owner), and the browser journey of A7-14.
- **After the push of `6b142ca`:** all three jobs of [GitHub Actions run 52236903922](https://github.com/ParthGoel1/TheTribunal_GoT/actions/runs/52236903922) passed. The Render preview answered correctly, including all 14 samples without a database.

### Failing first, then passing

| Slice | Before the code | After |
|---|---|---|
| Registry and costs | The new tests could not load `app.costs` | 112 passed with related tests |
| Budget and call records | The new tests could not load `app.budget` | 35 passed |
| Retry policy and deadline | 6 failed, 17 errors, 1 passed | 24 passed |
| OpenRouter client | The new tests could not load `app.openrouter` | 105 passed |
| Live switch, estimates, API | The new tests could not load `app.live` | 38 passed |
| Interface | 35 failed, 185 passed | 220 passed |

Where a whole module was missing, the first failure says little about single rules. So eight safeguards were broken one at a time in a separate copy. Each fault was caught:

| Fault | Caught by |
|---|---|
| No lock between budget decisions | `test_simultaneous_starts_never_reserve_more_than_the_budget` |
| Unknown cost counts as zero | `test_attempts_cannot_outgrow_their_trial` |
| No budget check for attempts | `test_an_attempt_needs_a_known_maximum` |
| Live inference on by default | The app refuses to start, so `test_live.py` can't load |
| Lost connection treated as a certain failure | `test_a_connection_lost_midway_leaves_the_outcome_unknown` |
| Reasoning tokens added to output | `test_a_complete_answer_keeps_its_details` |
| Another model's answer accepted | `test_a_substitute_is_refused_and_recorded` |
| Cut-off reply repeated | `test_a_cut_off_reply_is_not_repeated_with_the_same_limit` |

**Errors found on the way:** our own field `within_output_limit` would have been sent to OpenRouter; a trial's page showed the original cost while the history showed the corrected one; the front page said that trials are simulated even with real models. All three are corrected. The first two have tests.

**Existing tests changed on purpose:** the waiting time before settling now covers a retry; a storage failure is recorded as `storage_failed` instead of `interrupted`; paid test trials need a budget; the expected migration is `0005` and the synthetic list is `synthetic-2`. One migration test now creates its old records with plain SQL.

### Required demonstrations

| Requirement | Evidence |
|---|---|
| A trial over budget makes no provider call | `test_a_refused_trial_sends_nothing_and_reveals_no_amounts`, `test_a_refused_attempt_sends_nothing_and_ends_the_trial` |
| Simultaneous authorizations can't exceed the budget | Eight simultaneous starts with room for two: two accepted. Four simultaneous attempts with room for two: two accepted |
| Tests can't reach an inference service | `conftest.py` stops every Python connection beyond this computer; `test_no_test_can_reach_another_machine` |

### Final results

| Check | Result |
|---|---|
| Backend tests | 1,015 of 1,015 collected tests passed, in nine parallel groups |
| Frontend tests | 220 passed |
| Lint, format, lock file, type check, build | Passed in a fresh clone |
| Container smoke test | Passed, with new checks that a key alone enables nothing and that a half-ready live setup doesn't start |
| CI on GitHub for these commits | **Not run**, because they are not pushed |
| Browser check by the agent | Paid setup and results at desktop and phone width, with invented models and an in-memory provider. No console errors or sideways scrolling |

### Requirement coverage

No requirement becomes complete, because nothing has run against a real provider.

| Requirement | Change |
|---|---|
| AC-27, NFR-03 | From not started to verified offline |
| AC-09, AC-18, NFR-01 | Backoff and a run deadline now exist |
| AC-11, FR-10 | Provider, finish reason, reasoning, settings and cost status are recorded |
| AC-03, FR-02 | Unusable models are refused with a reason. The real list is open |

### Result commits

- `ccb18bf` feat(models): register prices, providers and limits, and calculate what a trial can cost
- `cdeaa8a` feat(budget): reserve every paid trial and attempt in PostgreSQL and keep fuller call records
- `7681445` feat(retries): tell failures apart, respect requested waits and end a trial by its deadline
- `803e6b2` feat(openrouter): add an injectable adapter that sends one bounded request and classifies the answer
- `72ad987` feat(live): keep real calls off until switched on, approved, budgeted and given a key
- `d530745` feat(frontend): show estimates, limits, refusals and what each paid call used and cost
- The commit containing this entry: documentation, decisions and evidence

### Limitations

- The invented answers follow the documentation. Real ones may differ; see "What only a real call can show" in [inference.md](inference.md).
- Refused calls hold their maximum until the owner settles them by hand.
- Anyone with a database must apply migration `0005`.
- The network guard covers Python code in the test process. PostgreSQL's own driver and helper processes are outside it, and they contact only the test database.
- No specification change was needed. DEC-53 to DEC-61 are proposals.

- **Not done:** no key, live call, purchase, hosted database or private case deployment, no push of these commits, and no Turn 8B work.
- **Review status:** waiting for the owner's review.

## Turn 8A.1: focused offline remediation (28 December 2026, started 13:33)

- **Pre-run commit:** the commit containing this heading, made on a clean tree at `0a1a809` on branch `review/turn-8a-offline-inference`, before any code changed. The seven Turn 8A commits on top of `6b142ca` are unchanged.
- **Why:** the published review of Turn 8A found eight limitations, and the owner's independent inspection found a possible ninth. Turn 8A and DEC-53 to DEC-61 are **not accepted**; they wait for this remediation and a final review.
- **Published review:** [pull request 1](https://github.com/ParthGoel1/TheTribunal_GoT/pull/1) at `0a1a809`. All three jobs of [run 52241665894](https://github.com/ParthGoel1/TheTribunal_GoT/actions/runs/52241665894) passed.
- **Task (summary of the owner's request):** fix the findings below on the review branch, offline, each behavioural change with a failing test first, then update the same pull request.

| ID | Finding | Scope |
|---|---|---|
| R8A-01 | An error inside an HTTP 200 answer could be retried after billable generation | FR-08, AC-09, AC-18 |
| R8A-02 | Answers without a model or provider name counted as clean experiments | FR-10, FR-14 |
| R8A-03 | Different names of one model passed as seven different models | FR-03, AC-03 |
| R8A-04 | A slow save could push a call past the deadline | FR-08, NFR-01 |
| R8A-05 | Budget checks relied on PostgreSQL's default isolation level | NFR-03, AC-27 |
| R8A-06 | A cautious reservation was called a maximum | NFR-03, AC-27 |
| R8A-07 | No permanent test covers older paid records in the migration | FR-10, AC-27 |
| R8A-08 | A temporary 402 without `Retry-After` was retried after an invented wait | FR-08, AC-09 |
| R8A-09 | To check: a cut-off reply that still parses may be accepted | FR-07, AC-08 |

- **Excluded:** keys, live calls, purchases, hosted databases, private material, merging, Turn 8B, `docs/owner-review.md`, and unrelated changes.

### Failing first, then passing

| Finding | Before the fix | After |
|---|---|---|
| R8A-01, 08, 09 | 145 failed, 99 passed in `test_openrouter.py` and `test_retry_policy.py`. After half an answer and an embedded 502, the role was asked twice. A cut-off reply that parsed was **accepted**, for advocates, judges and stored replies, so R8A-09 is confirmed. A 402 without `Retry-After` was repeated | 244 passed |
| R8A-03 | Seven entries with one canonical slug passed as seven models (checked with the old rule). 18 failed in `test_model_config.py` and 26 in the setup form, partly because the shared cases have a new shape | 289 passed in related files, 228 in the frontend |
| R8A-02 | 9 of 12 trials with missing names failed the new test: they were listed as comparable | 48 passed |
| R8A-04 | 15 failed, 3 errors, 1 passed. Some failed only because the new method or a test helper was missing, so fault 12 below is the better evidence | 19 passed |
| R8A-05 | 13 failed, 13 passed. Reproduced: **$0.275 reserved in a trial approved for $0.172**, and $0.688 against a limit of $0.430 for starts | 26 passed |
| R8A-06 | 3 frontend tests failed on the old wording. The test for a growing prompt passed at once, because that protection existed | 236 passed in the frontend |
| R8A-07 | 6 failed, 23 passed: `show` hid the older calls while no budget was set, and then crashed on them (`NoneType.__format__`). The database rules were already right | 29 passed |

**Each protection was then broken on purpose** in a separate copy: 21 faults, each run against its tests. 20 were noticed. The other one, listing simulated trials with real ones, was not, because two checks prevent it; with both broken, the test failed. The faults:

- Retries (6): embedded error treated as a refusal; refusal that shows work repeated; unknown outcome repeated; 402 repeated without `Retry-After`; cut-off reply accepted; cut-off reply repeated.
- Identity (5): missing names count as verified; later conflict ignored; simulated trials mixed in; Version 2 counts identifiers; no check for shared names.
- Deadline (3): **no second check**; a doubtful call becomes unsent; an answered call becomes unsent.
- Budget (7): any isolation level; no lock; corrections without the lock; the server's default isolation; older unknown costs ignored; older unknown costs hidden; attempts not checked against their trial.

### Found on the way

- **Costs could be lost.** If a failure or doubt was reported after its trial had been settled, its text and cost weren't kept. They are now saved as later information.
- **The owner's `show` command failed** on paid calls without a reservation (R8A-07).
- **A cut-off result accepted earlier** could have been reused in a new trial. It is now skipped. The old record is unchanged.

### Existing tests changed on purpose

- One test expected that a cut-off reply is accepted if it parses. It now expects a refusal (R8A-09).
- Retries after an embedded error, 502 or 529 and an unknown form are now expected to be unknown outcomes (R8A-01).
- Simulated comparisons ask for simulated trials. Fake replies say how they ended. The expected migration is `0007`, and the synthetic list is `synthetic-3`.
- Frontend tests expect "reserved" instead of "maximum" and "at most".

### Final results (local)

| Check | Result |
|---|---|
| Backend tests, working copy | 1,286 of 1,286 passed |
| Backend tests, clean clone | 1,284 passed, 2 skipped: they need the private case files |
| Lint and format, lock file | Passed in the clean clone |
| Frontend tests, type check and build | 236 passed; build passed in the clean clone |
| Container smoke test | Passed in the clean clone, with migrations up to `0007` |
| Migrations | A new database, and paid records from `0002` to `0006`, whose rows stay identical |
| Repeated concurrency tests | 30 tests, 20 times, five at a time: no failure |
| Network guard | Active in every backend test |
| Browser check by the agent | **Not done** for the new wording. Component tests cover it |
| GitHub Actions | See the pull request. A commit can't contain its own CI result |

### Result commits

- `92eac35` R8A-01, 08, 09: retries, 402 and cut-off replies
- `0e4c663` R8A-03: seven different underlying models
- `b31b625` R8A-02: confirmed and unconfirmed identity
- `824c947` R8A-04: second deadline check, migration `0006`
- `5ac1f8f` R8A-05: isolation rule and lock, migration `0007`
- `f69eb9d` R8A-07: older paid records and the owner's command
- `102c513` R8A-06: reservations named as such
- `e51596b` decisions and guides
- The commit containing this entry: evidence

### Limitations

- Nothing has been seen with a real provider. That a 429 or 503 comes before any work is OpenRouter's documentation, not an observation.
- A reservation is a calculation, not a guarantee. Calls already sent can't be recalled. Only a hard limit on the provider's key covers that.
- Whether two registry entries are really different models needs a person (see [inference.md](inference.md#approved-models)).
- An unusable name in an answer is stored like a missing one.
- `comparable_trials` has no page yet. Comparisons are planned for Turn 11.
- Existing databases need migrations `0006` and `0007`.

- **Not done:** no key, live call, purchase, hosted database, private material, merge or Turn 8B work. `docs/owner-review.md` was not created.
- **Review status:** waiting for the owner's review. Turn 8A and DEC-53 to DEC-61 are not accepted.

## Acceptance and merge of Turn 8A and Turn 8A.1 (28 December 2026, 18:30)

- **Owner's decision (summary):** the owner accepts Turn 8A and Turn 8A.1, including DEC-53 to DEC-61 as revised. This covers offline implementation and verification. Behavior with a real provider remains unverified. The owner authorized the merge into `main`. Excluded: Turn 8B, live inference, paid calls, infrastructure, production databases and another audit.
- **Before the merge:** the head of [the pull request](https://github.com/ParthGoel1/TheTribunal_GoT/pull/1) was still `f67c337`, with 17 commits, no comments and all three jobs passed ([run](https://github.com/ParthGoel1/TheTribunal_GoT/actions/runs/52257010294)). `main` was still at `6b142ca`.
- **Merge:** merge commit `d797b52`. All 17 commits keep their hashes, and the files are identical to `f67c337`.
- **This entry's commit** changes documentation only. The entries above keep their original wording, so "waiting for the owner's review" there describes the moment of writing.

### What is verified, and how

| Verified offline | Unverified until a real call is made |
|---|---|
| Requests, retries, refusals and unknown outcomes, with answers invented from OpenRouter's documentation | How OpenRouter and its providers really answer, fail and rate-limit |
| Reservations, limits and corrections in real PostgreSQL | Real prices, token counts and bills, and whether a reservation covers them |
| Sorting answers into confirmed and unconfirmed identity | Whether answers name their model and provider |
| Time limits, with simulated delays | Real response times, and so the 90 and 540 seconds |
| Checks of the output format | Whether real models follow the format, and the quality of what they write |

### Render preview at `d797b52` (18:32)

Render deployed the merge by itself: the model list changed from `synthetic-1` to `synthetic-3`.

| Check | Observed |
|---|---|
| Health | 200, `ok` |
| Public page | Loads in the browser, without console errors |
| Samples | All seven, for both versions, answered 200 and were labelled as samples. One was also run on the page |
| Private data | The case, trials, starting and estimates answer 401 without sign-in. Guessed file paths return the app's page or an error, never a file |
| Course text | 33 responses, including the page's script, were compared with the private files. One match of six words: our own placeholder text next to a field name |
| Live inference | Off: only synthetic models are listed, and there is no database, without which live mode can't start. Render's own settings were not opened |

- **Not checked:** sign-in and saved trials on the preview, because it has no database.

## Turn 8B, preparation: model eligibility and live-run plan (28 December 2026, started 18:40)

- **Pre-run commit:** the commit containing this heading, made on a clean tree at `24a84db` on `main`, before any calculation or other change.
- **Task (summary of the owner's request):** check seven proposed models against OpenRouter's public metadata and documentation, propose replacements where needed, calculate reservations and expected costs offline with the real case sizes, and prepare key setup, an isolated development database and a minimal live test plan. Then report and stop.
- **Scope:** FR-02, FR-03, FR-10, NFR-02, NFR-03, AC-03, AC-27. Research and offline calculation only.
- **Excluded:** paid inference, any API key, sending course material anywhere, switching live inference on, `live_models.json`, purchases, infrastructure, evaluation tooling and another audit.

### Result

- **Changed:** documentation only: `docs/live-run-plan.md` (new), `docs/decisions.md` (DEC-62, proposed), `docs/inference.md` (a link), `CLAUDE.md` and this file. No application code changed, so the test suites were not run again.
- **Sources:** OpenRouter's public model, endpoint, provider and zero-retention lists and its documentation, read without a key; the deprecation and structured output pages of OpenAI, Google and Microsoft; DeepInfra's documentation; the model card of Qwen3. Findings are in the [plan](live-run-plan.md).

| Check | Observed |
|---|---|
| Registry entries for the proposal, built in a temporary file outside the repository | All seven usable. No configuration issue for either version |
| `gpt-5-mini` with the parameters Azure lists | `incompatible` |
| Costs with the real case, read locally | Version 1: $0.00307819 estimated, $0.02563232 reserved. Version 2: $0.01390257 and $0.11586368. The seven roles add up exactly to each trial |
| Migrations on an empty, disposable PostgreSQL 17 | `0007 (head)` |
| `manage_budget show`, `set 0.20`, `show` there | No budget at first, then $0.20 with $0 committed. The container was removed |
| Starting with live inference on, a placeholder key and no model list | Refused: "There is no usable list of real models" |

- **Privacy:** requests went only to public pages and named only models. No case text was sent.
- **Not checked:** everything that needs a real call. The keychain commands were not run, because the key is the owner's. Whether the entries are true still needs the owner's own check.
- **Not done:** no key, paid call, `live_models.json`, purchase, infrastructure or push.
- **Review status:** waiting for the owner's decision on DEC-62 and spending.

## Turn 8B, live tests with invented material (28 December 2026, started 18:48)

- **Pre-run commit:** the commit containing this heading, made on a clean tree at `d350368` on `main`, before any code changed or paid call was made.
- **Owner's approval (summary):** DEC-62, the seven models, providers and provisional settings, subject to a check whether Google Vertex should serve `gpt-6-luna` instead of OpenAI. Authorized: `live_models.json`, a minimal tool for single calls that reuses the adapter, and live calls with invented material only, up to **$0.80 in total** on the dedicated $1 key in the owner's keychain.
- **Scope:** FR-02, FR-03, FR-08, FR-10, NFR-02, NFR-03, AC-02, AC-03, AC-11, AC-27. One call to `gpt-oss-120b`, then one to each other model, then if practical one whole trial with an invented case.
- **Stop if:** the next reservation could pass $0.80, another model or provider answers, costs disagree with OpenRouter's records, a key or private file could be exposed, or billing behaves unexpectedly.
- **Excluded:** the official case and all course material, other models, account settings, production infrastructure, evaluation tooling and Turn 9.

### Offline preparation

- **Provider for `gpt-6-luna`: OpenAI stays.** Both endpoints were compared on 28 December 2026 at 13:18 UTC. Parameters, limits, prices and canonical name are the same. Uptime over a day was 100% at Google Vertex and 71% at OpenAI, and 100% at both over the last half hour. But OpenRouter's list of endpoints without training or ordinary storage has this model at OpenAI and Azure, not at Vertex, and no documentation of our schema keywords for this model at Vertex was found. So Vertex isn't shown to be fully compatible, which the owner required for a change.
- **Added:** `backend/app/live_models.json`, `backend/tools/probe_model.py` (one call, no repeat) and `backend/tools/invented_case.py`. In `pipeline.py`, `_call` became `call_model`, so that the tool shares it.
- **Spending:** each probe is reserved in `docs/live-probes.jsonl` before it is sent. Probes, database trials and the next reservation together may not pass $0.80. A call of unknown cost keeps its reservation. The database's own budget doesn't know the probes, so it must be set to what they leave.

| Check | Observed |
|---|---|
| RED | `test_probe_model.py` couldn't import the missing tool |
| GREEN | 98 passed in the new tests and those of the switch and the pipeline |
| Backend suite, in four parallel parts | 512, 492, 156 and 151 passed: 1,311 |
| Ruff, frontend tests, container smoke test | Passed. The smoke test now expects a refusal without a database, because the model list exists |
| Text shared by the probe prompts and the private files | At most five words in a row ("verdict justified or not justified", our own format) |
| Whole trials of both versions with a stand-in provider, on a temporary database since removed | Ran to their end |

- **Live state:** the database `tribunal-live-dev` is at `0007`, without a budget. OpenRouter accepted the key for a free request about its own limits: $0 used, but **a limit of $5 instead of $1**. Paid calls wait for the owner, because the approval names a $1 key.

### Live calls (28 December 2026, started 18:53)

- **Pre-run commit:** the commit containing this heading.
- **Owner's decision:** use the key with its $5 limit. The $0.80 ceiling stays, without a $1 limit at the provider behind it. This applies to these tests with invented material.

### Live results

One call to each model with the invented case, in its Version 2 role, 28 December 2026. Every answer named the approved model and provider, met its schema and ended with `stop`. Nothing was repeated.

| Role | Model | Provider | Tokens read / written / reasoning | Seconds | Cost |
|---|---|---|---|---|---|
| Judge A | `openai/gpt-oss-120b` | DeepInfra | 1,653 / 401 / 141 | 14.9 | $0.00012815 |
| Jon Snow | `openai/gpt-6-luna` | OpenAI | 783 / 428 / 0 | 4.3 | $0.00029230 |
| Tyrion Lannister | `qwen/qwen3-235b-a22b-2507` | Parasail | 624 / 467 / 0 | 8.3 | $0.00046096 |
| Grey Worm | `mistralai/mistral-small-3.2-24b-instruct` | Parasail | 613 / 394 / 0 | 8.8 | $0.00017337 |
| Daenerys Targaryen | `google/gemini-3.1-flash-lite` | Google | 920 / 474 / 0 | 2.9 | $0.00094100 |
| Judge B | `deepseek/deepseek-v4-flash` | Parasail | 1,599 / 329 / 0 | 1.5 | $0.00031598 |
| Judge C | `google/gemini-3-flash-preview` | Google | 2,038 / 321 / 0 | 4.2 | $0.00198200 |

**One Version 2 trial with the invented case,** through the store, the budget and the pipeline, started by a temporary script outside the repository. The normal app can still load only the verified official case. Trial `2ce77969-0cc3-4507-b056-6899bd664823`: `completed`, `verified`, seven calls without a retry, 27 seconds, $0.00506819 with every cost known. It had reserved $0.10032278.

| Check | Observed |
|---|---|
| Each of the 14 calls against OpenRouter's record of it | Same model, provider, tokens and cost. We round up to eight decimals |
| OpenRouter's total for the key | $0.009361943, the exact sum. It appeared a few minutes late |
| Total against the ceiling | $0.00936195 of $0.80 |
| Reservations | Every call cost less than reserved |
| The key in the repository, its history or the database log | Not found |

- **Names:** answers give the requested ID. OpenRouter's own records give the canonical name. Both are in the registry.
- **`gemini-3-flash-preview` reported no reasoning tokens** although `low` was requested. No setting was changed.
- **Privacy:** only the invented case and our own published instructions and role names were sent. Each request excludes providers that collect data, but doesn't require zero retention. The account settings for logging and for use of our text can't be read with this key, so they are **not checked**.
- **Not tested live:** the official case, a Version 1 trial, `gpt-oss-120b` as an advocate, a retry, a refusal or a timeout. One day and two calls for each model say little about reliability.
- **State left behind:** the container `tribunal-live-dev` runs locally with this trial. Its budget is 0, so nothing more can start.
- **Not done:** no push, deployment, account change or Turn 9 work.
- **Review status:** waiting for the owner's review.

## Turn 8B, zero data retention check (28 December 2026, started 18:59)

- **Pre-run commit:** the commit containing this heading, made on a clean tree at `ecf4f7d`.
- **Owner's instructions (summary):** the course instructor supplied the key, and the owner doesn't control its account, limit or privacy settings. Don't try to change them or ask for another key. The ceiling of $0.80 includes everything already spent. Before the official case is run, find out whether the chosen endpoints support explicit zero-data-retention routing for each request, and report problems.
- **Excluded:** the official case, account settings, and changes to what the app sends.

### Zero data retention results

Read on 28 December 2026 at 13:29 UTC from OpenRouter's [list](https://openrouter.ai/api/v1/endpoints/zdr) and [documentation](https://openrouter.ai/docs/guides/features/zdr). The live calls used the invented case and a temporary wrapper outside the repository that added `provider.zdr: true`. The app itself **doesn't send this yet**.

| Model | Endpoint | Listed as | Call with `zdr: true` |
|---|---|---|---|
| `openai/gpt-oss-120b` | `deepinfra/bf16` | Zero retention | Passed |
| `qwen/qwen3-235b-a22b-2507` | `parasail/fp8` | Zero retention | Passed |
| `mistralai/mistral-small-3.2-24b-instruct` | `parasail/bf16` | Zero retention | Passed |
| `deepseek/deepseek-v4-flash` | `parasail/fp8` | Zero retention | Passed |
| `openai/gpt-6-luna` | `openai` | **Safety retention** | Passed |
| `google/gemini-3.1-flash-lite` | `google-vertex/global` | **Safety retention** | Passed |
| `google/gemini-3-flash-preview` | `google-vertex/global` | **Safety retention** | Passed |

- **What the flag does:** it can only make routing stricter, without any change to the account. It excludes endpoints that OpenRouter classes as storing or training.
- **What it doesn't do:** it still reaches safety retention endpoints if the account allows them. The last three calls show that this account does. No setting of a single request excludes them. That needs an account setting or a guardrail, which aren't ours to change.
- **Version 1** can therefore run entirely on zero retention. **Version 2** can't, with three of its models.
- **Strict alternatives for the three:** both Gemini models have none on the list. `gpt-6-luna` has one at Azure, which doesn't fit our request, for the same reasons as `gpt-5-mini`.
- **Limits of this evidence:** a successful call shows that the endpoint is allowed, not that nothing was stored. That rests on what OpenRouter and the providers state. OpenRouter's own logging depends on the account, which the course instructor controls and we can't read.
- **Correction:** the plan said that all seven are in the zero retention list. That is true, but the list includes safety retention, which applies to three of them.
- **Cost:** seven calls for $0.00414627, equal to OpenRouter's records. The total is now $0.01350822 of $0.80.
- **Not done:** no official case text, account change, code change or push.

## Turn 8B, official case (28 December 2026, started 19:01)

- **Pre-run commit:** the commit containing this heading, made on a clean tree at `cd057fa`, before any official text was sent.
- **Owner's approval (summary):** the tests with the invented case are accepted. The seven models, providers and settings are approved for the official case, and its text may be sent to OpenRouter and these providers. Authorized: **one Version 1 and one Version 2 trial**, through the normal app, without argument reuse, Version 1 first. No further whole trial if one fails.
- **Spending:** the ceiling of $0.80 stays and includes everything spent before. The approval names $0.009361943; the retention check afterwards brought it to $0.01350822, which is what counts here.
- **Settings:** unchanged. `zdr: true` was proposed but not approved, so it isn't sent.
- **Scope:** FR-01 to FR-11, FR-18, NFR-01 to NFR-04, NFR-07, AC-01 to AC-12, AC-20 (in part), AC-27.
- **Excluded:** changes to the case, prompts, profiles or rules, a human verdict, an evaluation framework, merging, deployment and Turn 9. Official text, prompts, answers and trial records stay out of Git.

### Official-case results

Both trials ran through the normal server and HTTP API: sign-in, estimate, start, background worker, PostgreSQL and history. Argument reuse was off. Version 2 started only after every Version 1 call matched OpenRouter's record. **Verdicts, texts and record IDs are private and not repeated here.**

| | Version 1 | Version 2 |
|---|---|---|
| Status | Completed | Completed |
| Models | `gpt-oss-120b` for all roles | The seven of DEC-62 |
| Valid results | 4 advocates, 3 judges | 4 advocates, 3 judges |
| Retries | 0 | 1: Judge A got HTTP 429, and the second attempt succeeded |
| Tokens in / out / reasoning | 19,868 / 3,316 / 378 | 21,752 / 3,855 / 145 |
| Time | 68.7 s | 48.5 s |
| Estimated / reserved | $0.00307819 / $0.02563232 | $0.01390257 / $0.11586368 |
| Reported cost | $0.00126512 | $0.00781663, and one call of unknown cost |
| Identity | Verified, 7 of 7 | Verified, 7 of 7 |

- **Before the runs:** migration `0007 (head)`, seven models in `live-2026-12-28`, and the case files matched their checksums.
- **Snapshot:** both trials point to the same snapshot, and its content matches its hash. Models matched the approved assignments.
- **Format:** three arguments from each advocate and closings of 34 to 112 words. Each judge gave one allowed verdict. No combined verdict exists.
- **Independence:** all three judges were called before any of them had answered. The prompt builder accepts only the case and the four advocates' results. Judge A's second attempt began after the others had answered, with the same prompt.
- **Records:** all 15 attempts have a status, settings and time. Every answered call also has tokens and a cost.
- **Costs:** all 14 answered calls equal OpenRouter's records in provider, tokens and cost. The key's own total rose by exactly their sum, so the 429 seems to have been free. OpenRouter gave no ID for it, so the app keeps it as unknown, counts its reservation of $0.00131811 and shows "at least".
- **Replay:** the server was restarted without a key and with live inference off. Both trials were read twice and equalled the results first returned. History lists both. The number of calls and the key's total didn't change. Both pages open in the browser without errors.
- **Budget:** back to $0. Total spent **$0.02258997 of $0.80**, or $0.02390808 with the unknown call.

**Light content check by the agent, not a human review.** Every answer addresses the question, states an objection and names a specific doubt. Points for the owner to check:

- **Hindsight:** one Version 2 advocate mentions consequences that came after the decision.
- **Facts outside the charge sheet:** one Version 2 advocate uses an event from the series, and a judge repeats it. The rules allow the series as a source, but the text doesn't name it as one.
- **Unsupported claims:** in both versions, single advocates state motives or attempts that the record doesn't contain.
- **Weak reasoning:** a Version 1 advocate proposes an alternative that contradicts who commanded the forces, and a judge adopts it. One Version 2 advocate mostly repeats the charge sheet's list of alternatives.
- **Unclear doubt:** one Version 2 judge words the doubt so that its effect on the verdict is hard to follow.

These are normal limits of the models. Prompts and models weren't changed because of them.

### Review before publication

- **Found:** the ledger of single calls held 14 OpenRouter request IDs, which belong to the key's account, and this repository is public. They were removed from every commit on the review branch. The probe tool now shows the ID and no longer saves it (RED: 1 failed; GREEN: 17 passed).
- **Effect:** four commits have new hashes on the review branch, and references to them here were updated. The local `main` was not changed and still has the old ones. It must not be pushed.
- **Not found:** a key, an email address, a local path, a restricted file, or eight consecutive words from the private case files or the trial records.
- **Checks:** backend 1,312 passed, frontend 236 passed, ruff passed.
- **Not done:** merge, deployment, Turn 9, a human verdict, or any change to the case, prompts, profiles or models. `zdr: true` is still not sent.

## Turn 8B acceptance, backup and merge (28 December 2026, recorded 19:19)

- **Pre-run commit:** `6672cc9` on the review branch, clean tree.
- **Owner's acceptance (summary, written by the agent):** Turn 8B and DEC-62 are accepted, including both official-case trials. This covers technical execution, model compatibility, accounting, persistence and replay.
- **What it doesn't cover:** the weaknesses in the arguments are acknowledged as limits of the models that need human evaluation. They don't justify another inference turn now. The results are structurally valid; that says nothing about how good the reasoning is.
- **Who checked what:** every check above, including the light content check, was done by the agent. No independent human evaluation of the two trials has been reported here.
- **Backup:** a full PostgreSQL dump was stored outside the repository, readable only by the owner's account. It was restored into a separate disposable database without network. All 11 tables were identical in row counts and checksums, with the same triggers, constraints and migration. Both official trials were there with 7 results each, 7 and 8 attempts, intact snapshots and the same costs. The original volume was only read.
- **Merge:** [pull request 2](https://github.com/ParthGoel1/TheTribunal_GoT/pull/2) was merged as `31d4d00`, with the branch's commits kept. Its head was the reviewed `6672cc9`, all three checks had passed, and the scan for request IDs, keys and local paths found nothing.
- **Local Git:** the old local `main` differed from the merged files only by the request IDs and older text. It was saved privately and never pushed, and `main` now follows GitHub. Nothing public was rewritten.
- **Unchanged limits:** the rate-limited call still has an unknown cost and counts at its reservation. `zdr: true` isn't sent, and OpenAI and Google may keep the Version 2 text they received to prevent abuse. Logging in the key's account can't be checked.
- **Deadline:** `spec.md` now says 29 December 2026, 23:55 IST, as the owner reported from course Session 9, slide 25.
- **Not done:** paid calls, account changes, production hosting, Turn 9.

## Turn 9: human judgment and product experience (28 December 2026, started 19:39)

- **Pre-run commit:** the commit containing this heading, made on a clean tree at `79721bb`, before any implementation.
- **Owner's instructions (summary):** build the optional human judgment in database, API and frontend. Redesign the reviewer's pages: separate case, setup and history pages, a compact header, a completed trial arranged for reading and deciding, aligned verdicts, and the case record within reach. Keep the visual identity.
- **Scope:** FR-01 to FR-03, FR-08 to FR-12, FR-15, FR-18, FR-19, NFR-01, NFR-02, NFR-05, NFR-07, AC-05, AC-10, AC-12, AC-15, AC-19 (part), AC-26.
- **Excluded:** paid calls, live inference, the key, changes to prompts, profiles, models or orchestration, comparison, rerun, publication, exports, merging and deployment. No judgment is recorded for the owner.
- **Data:** the original database is only read. Pages are inspected on a disposable copy, and judgments are written only by test reviewers there.

### Design direction before building

| Problem seen | Direction |
|---|---|
| The same illustrated masthead on every page | Keep it for visitors. Signed-in pages get a slim damson bar with a small version of the arches |
| Setup below the whole case, one address for both | `/` for the case, `/new-trial` for the setup, `/trials` for the history |
| Three long judgments side by side, misaligned by retry messages | Three aligned seats with only the verdict and its author, then one reader for the full text. Side by side remains a choice on wide screens |
| Claims and evidence look alike | Numbered claims, with each piece of evidence labeled and set apart |
| Checking a claim means leaving the trial | The trial's own case record in a drawer, read from its snapshot |
| Costs and setup at the end, progress first | Identity, time and cost in the page header. Progress and attempts go into the execution details once a trial has ended |
| Nowhere to decide | **Your judgment**, the only damson section on the page |

### What was built

- **Storage and API** (`ab2a75b`, `8bd270c`): saving, replacing and reading a judgment, migration `0008`, a trial's own case and title from its snapshot, and default assignments in the registry.
- **Interface** (`b86d2da`, `b3b05be`): navigation, briefing, setup, running and completed trials, reader, case drawer, **Your judgment** and history.
- **Not changed:** prompts, profiles, case files, model assignments, orchestration and existing trial records.

### RED and GREEN

| Part | RED | GREEN |
|---|---|---|
| Judgment storage and API, registry defaults, schema | 36 failed for the missing behavior, 62 passed | All pass |
| **Your judgment** in the browser | 13 of 13 failed against an empty component | 13 passed |
| Rest of the interface | Written after the code, or existing tests adapted to the new structure. **No failing run came first**, except that 64 old tests described the old structure | 280 frontend tests pass in total |

Existing tests kept what they guarantee: seven complete texts, no tally, equal verdicts, provenance and failures.

### Regression, run locally by the agent

| Check | Result |
|---|---|
| Backend tests with real PostgreSQL, in six parallel parts | 1,352 passed |
| Ruff lint and format | Passed |
| Frontend tests | 280 passed |
| Type check and production build | Passed |
| Container smoke test | Passed |

### Browser checks by the agent, not a human review

Chrome at 1440, 1024 and 390 px, against a disposable copy of the database and with live inference off:

- **Pages:** case, setup, history, both live trials, a running trial, completed, retried, recovered and three failed simulated trials, landing page and samples.
- **Automated in the browser:** axe including contrast, no horizontal overflow, target sizes, line length, equal and aligned verdicts, back, forward and refresh. No open findings.
- **Drawer:** the focus stays inside, Escape closes it, the focus returns, the page doesn't move and the reading position is kept.
- **Reading asks for nothing:** opening a stored trial and changing between all texts sent only `GET` requests, and none while switching.
- **Judgment:** as a test reviewer only. Saving without a choice, a lost connection with the input kept, saving, reloading, editing, and the note in the history.
- **Defects found and fixed this way:** a jump inside the drawer scrolled its title and **Close** out of view on phones; the version pictures stuck out of their cards at 1024 px; one heading skipped a level.
- **Database still at `0007`:** both live trials open with their case. A new judgment is refused, with the reason at the top of the page.

### Data and limits

- **Original database:** only read. Trials, calls and results have the same checksums as before the turn, it is still at `0007`, and it holds no human judgment. The owner decides when to back it up and apply `0008`.
- **Paid calls:** none. The key wasn't read.
- **Not checked:** a real screen reader, Safari and Firefox, physical phones, and hosted use.
- **Known limits:** a judgment saved in a second tab replaces the first without a warning. Unsaved input survives moving between pages but not closing the tab, which asks first. The API returns single judgments to the trial's owner while the last ones are still missing; only the interface holds them back.
- **For the owner:** the visual result, DEC-63 to DEC-68, and an own judgment of the trials.

## Turn 9 acceptance, merge and local migration (28 December 2026, recorded 20:25)

- **Owner's acceptance (summary, written by the agent):** Turn 9 and DEC-63 to DEC-68 are accepted as proposed. The owner also decided the hosting (DEC-69).
- **Merge:** [pull request 3](https://github.com/ParthGoel1/TheTribunal_GoT/pull/3) was merged as `ee02c3a`, with its six commits kept. Before that, its head was the reviewed `3a45e43`, `main` hadn't moved, and all three checks had passed. The merged files equal the reviewed ones.
- **Backup:** with the app stopped, a new dump of the original database was stored in the private folder. Restored into a disposable database without network, all 11 tables had the same row counts and checksums. The Turn 8B backup still matches its own checksum.
- **Migration:** `0008` was applied to the original database. Afterwards every table had the same row count and checksum as before, except the one that holds the version. Both official trials are complete, with 7 results each and 7 and 8 attempts, and load through the new code with their snapshots. There is no human judgment, and the budget is 0.
- **Local app:** rebuilt and restarted on port 8000 with live inference disabled and no OpenRouter key in its environment. It reports that storage is ready, and refuses the case without sign-in.
- **Public preview:** serves the new interface. Health answers, samples work, and there is no database or sign-in. Case and trials answer 401. The page and its files were compared with the private case text in sequences of eight words; the only match is the question that the README also shows.
- **Not done:** paid calls, new infrastructure, Turn 10.

## Turn 10: hosting and reviewer access (28 December 2026, started 20:29)

- **Pre-run commit:** `c4cc976` on `main`, clean tree, equal to GitHub.
- **Owner's request (summary, written by the agent):** host on the existing free Render service with free PostgreSQL and no purchases; limited database permissions, backups, restoring and shutdown handling; sign-in limits behind the proxy; separate reviewers for the owner, the professor and an assistant; a safe way to hand out codes; checks of cold starts, persistence and interrupted trials; and one shared OpenRouter key instead of the keys of DEC-07. Covers FR-17, FR-19, NFR-01 to NFR-03, NFR-07, AC-17, AC-20 (storage part), AC-26 and AC-27.
- **Later the same turn, also from the owner:** the official case may be hosted behind sign-in for the intended course evaluation, and the OpenRouter integration may be set up on the server. This is the project owner's decision. **The course instructor hasn't explicitly confirmed it.**
- **Not included:** paid calls (each amount needs its own approval), changes to the local database, Turn 11.

### Facts checked before building

| Fact | Source on 28 December 2026 | Consequence |
|---|---|---|
| A free service sleeps after 15 minutes without requests, takes about a minute to wake, and may restart at any time | [Render](https://render.com/docs/free) | A trial has at most nine minutes and starts with a request, so sleep alone can't interrupt it. A restart can |
| No shell and no one-off jobs on the free plan | The same | Migrations, reviewers, budget and backups are managed from the owner's computer |
| Free PostgreSQL: 1 GB, one per workspace, expires after 30 days, deleted 14 days later, no backups | The same | Backups by hand, and a tested way to move to a new database |
| Render sends SIGTERM and stops the app after 30 seconds. During a deployment, the old app gets it 60 seconds after the new one is ready | [Render](https://render.com/docs/deploys) | The app must finish within 30 seconds |
| Cloudflare in front of Render refuses a request that brings its own `CF-Connecting-IP` (403), but lets a made-up `True-Client-IP` through | Two requests to the preview | Only `CF-Connecting-IP` can identify a visitor |
| Secret files are readable only for group 1000 in a container | [Render](https://render.com/docs/docker-secrets) | The app's user joins that group |

### What was built

| Commit | Content |
|---|---|
| `2d34a3f` | Sign-in limit for each real visitor, protective headers, no automatic API pages, the case as one secret file |
| `096f6b9` | The limited database account |
| `0811a2a` | The owner's tool for the hosted database |
| `32b1b3c` | Stopping within Render's limit, and a container check with limited rights |

No migration was added. The local database `tribunal-live-dev` wasn't touched.

### RED and GREEN

- **Sign-in, headers and case file:** 17 of 23 tests couldn't pass before the code existed. Two IPv6 cases were found and added later. All pass.
- **Limited account:** 28 of 28 failed before. Three then failed because of mistakes in the tests, not in the rights.
- **Owner's tool:** its tests were written before the tool but first run together with it, so **there is no separate failing run**. Recording a corrected cost was added later, with a failing test first.

### Regression, run locally by the agent

| Check | Result |
|---|---|
| Backend tests with real PostgreSQL, in six parallel parts | 1,423 passed, and 1 more added afterwards |
| Frontend tests | 280 passed |
| Ruff lint and format | Passed |
| Container smoke test | Passed |
| Chrome at 1440 and 390 px with the new content policy | Reading, visiting and judging without problems, on a disposable copy |

### What the container check now shows

It runs the image as Render would: with the limited account, and a case file that only root and group 1000 can read.

- The app can't add a reviewer with its own account.
- After a stop signal during a trial, the trial finished, the app stopped in 8 seconds, and the session still worked after the restart.
- A trial cut off without warning is settled as interrupted, and its call isn't repeated.

### Limited account and backups, against real PostgreSQL

- The administrator in these tests is no superuser. Completed, failed, recovered, unknown and interrupted trials, judgments and paid trials with an invented provider all work with the limited account.
- It was refused in 20 attempts to change people, codes, sessions, records, rules or the budget.
- A backup restored into an empty database gave identical records, and the app's account could be set up again. A database with content is refused.

### Not verified yet

**Nothing has been checked with a hosted database, because it doesn't exist yet.** These steps need the owner's Render account ([hosting.md](hosting.md#setting-it-up)). After that:

- whether Render's administrator may create the limited account, and whether its certificate passes the strict check
- the sign-in limit with real addresses, and the cookie over HTTPS in the browser
- both versions, history, replay, judgments and recovery on the hosted site
- waking up, a deployment during a trial, and records after a restart

### Merge of the code (28 December 2026)

- **Owner's approval:** DEC-72 to DEC-75 and the merge. This doesn't accept the turn as a whole, because the hosted checks above are still open.
- **Merge:** [pull request 4](https://github.com/ParthGoel1/TheTribunal_GoT/pull/4) was merged as `855b26e`, with its commits kept. Its head was the reviewed `48fa25a`, `main` hadn't moved, and all three checks had passed.

## Turn 10: checks on the hosted site (28 December 2026, 20:50 to 21:50)

The owner created the database and configured Render. The agent then tested https://tribunal-6rzy.onrender.com at `179b0ab` and later `e917e9b`, with temporary reviewers, the fake model and the official case. No paid call was made. **This was not a human review.**

| Check | Result |
|---|---|
| Setup | PostgreSQL 17.12 at migration `0008`. The strict certificate check passed. Render's administrator could create the limited account, and the site uses it |
| Budget | $0, and no paid trial exists. The site's account can't add budgets or reviewers |
| Case | The signed-in answer equals the approved files exactly |
| Cookie | `Secure`, `HttpOnly`, `SameSite=strict`, 12 hours, and invisible to scripts |
| Both versions | Completed with 7 results each. Starts were accepted in 0.3 to 0.7 seconds, and trials took 9 to 15 seconds |
| Retry, failure, unknown outcome | As designed: 9 attempts, 3 results, and no repeated call |
| Recovery | A reused argument gave a recovered trial, labeled as such |
| Separation | Another reviewer gets 404 for a trial, its case and its judgment. Visitors get 401. A request from another site gets 403 |
| Judgment | Saved, edited and still there after a reload. The AI results didn't change |
| Chrome at 1440 and 390 px | Case, start, refresh during a trial, replay with reading requests only, judgment, history and sign-out, without errors |
| Interrupted trial | A trial was left in the state that a killed app leaves behind. The hosted app settled it as interrupted after 177 seconds and didn't repeat its call |
| Backup | Taken from the hosted database and restored on the owner's computer: all records identical |
| Cold start | **Not shown.** After 17 minutes without our requests the site answered in 0.5 seconds, so it hadn't gone to sleep |

### Sign-in limit: a false alarm, corrected

- **First test, invalid:** ten wrong codes over IPv4 also blocked "IPv6". The agent concluded that the site couldn't tell visitors apart. In fact the test computer had no IPv6 connection, and `curl -6` silently used IPv4. Cloudflare's own page showed the same address for both. Blocking both was right.
- **What was changed because of it:** [pull request 5](https://github.com/ParthGoel1/TheTribunal_GoT/pull/5), merged as `e917e9b` after all checks had passed. It ignores stray spaces in the setting, says at the start how sign-ins are counted, and warns if no usable header arrives. These are useful but weren't the cause of anything.
- **Valid test:** a GitHub Actions runner was the second visitor. While the owner's computer was blocked, the runner still got its own ten attempts and was refused from the eleventh ([run](https://github.com/ParthGoel1/TheTribunal_GoT/actions/runs/52332604569)). Every attempt carried different made-up `X-Forwarded-For` and `True-Client-IP` headers, without effect. The runner sent only wrong codes, from a temporary branch that was never merged.
- **The other direction:** passed. After a restart had cleared the counts, the runner was blocked again after ten wrong codes, and the owner's computer still signed in with a correct code.

### A deployment during trials

While Render replaced the app with `e917e9b`, a test reviewer started one simulated trial after the other for five and a half minutes. **All 33 completed, and no request failed.** Render lets the old app run for about a minute after the switch, which is longer than a simulated trial takes. A live trial can take longer, so one can still be interrupted by a deployment.

### Still open

- A real cold start. The service didn't go to sleep during the test
- A real screen reader, Safari, Firefox and physical phones

### Preparing the live trials

- **Budget:** the owner approved $0.50 in total for the hosted database. It was set at 21:43, twice within the same second: by the agent and with the note "Hosted live verification". Limits replace each other, so it is $0.50.
- **Live inference:** the owner added the key at Render and switched it on. The agent didn't see the key.
- **Free check at 21:44:** the site offers exactly the seven approved models. The estimates equal those of Turn 8B: $0.0031 for Version 1 with $0.0256 reserved, and $0.0139 for Version 2 with $0.1159 reserved. Neither is refused.
- **Access:** the three test reviewers are revoked, and their codes are deleted.

The test trials can't be deleted. They belong to the reviewers "Hosted test A", "B" and "C" and are visible to no other reviewer. The project owner created their own reviewer with the tool; the agent never saw that code.

### The live trials (28 December 2026, 21:50 to 21:53)

The owner started one trial of each version on the hosted site, with the official case. The agent made no paid call. It checked the stored records without printing any text.

| | Version 1 | Version 2 |
|---|---|---|
| Trial | `4c97b684-a197-4640-b793-bec4f56bfa5a` | `e3cbd20e-9bdc-4e14-871e-4b3663574c32` |
| Result | Completed, 7 results | Completed, 7 results |
| Time | 25.8 seconds | 29.1 seconds |
| Calls | 7, no retries | 7, no retries |
| Cost (estimated, reserved) | $0.00130445 ($0.00307819, $0.02563232) | $0.00797646 ($0.01390257, $0.11586368) |
| Models | `openai/gpt-oss-120b` for all roles | The seven approved models, one for each role |

- **Identity:** all 14 answers name the requested model and its approved provider, so both trials are "verified". Both used the same snapshot.
- **Costs:** all 14 were reported, each is below its reservation, and they add up to the totals. $0.00928091 of the $0.50 is used.
- **Persistence and replay:** the owner typed their code into a hidden terminal prompt, which a script sent to the site. The agent didn't see it. Through that session both trials and their case could be read, and two readings were identical. Afterwards there were still exactly 14 paid calls. The session was then signed out and answered 401.
- **Backup:** made after the trials and restored with identical records.
- **Not checked:** OpenRouter's own bills for these calls, because the agent didn't use the key. The quality of the arguments is the owner's to judge.

**Turn 10 closed** on the owner's instruction, once these checks had passed. The cold start stays unverified.

## Turn 11: comparison, exports and rerun (29 December 2026, 12:41 to 13:10)

**The evidence in this part comes from the agent's checks before the owner's review.** The acceptance is recorded in the next part. Pre-run commit: `97ff086`, equal to `main` on GitHub, with a clean tree. Branch: `review/turn-11-comparison-exports-rerun`.

**Task, in short:** let a reviewer compare two of their completed trials, download a trial's protocol and call ledger, and run a setup again after a confirmation. Defer publication. No paid calls, and no change to prompts, models, the hosted site, its database or its budget.

**Covers:** FR-13, FR-14, FR-16; AC-13, AC-14, AC-16; the rerun part of AC-22, as narrowed by DEC-80 (proposed). **Not met:** FR-20 and AC-25, deferred by the owner in DEC-77.

### What was built

| Commit | Content |
|---|---|
| `f064f35` | The approved scope, the deferral, and proposals DEC-78 to DEC-82 |
| `63cd9fa` | Exports, rerun checks, and separate hashes of case, prompts, output format and settings |
| `9701102` | Comparison page, download buttons and rerun drawer |

No migration and no new dependency.

### RED and GREEN

| Part | RED | GREEN |
|---|---|---|
| Backend | 40 of 73 tests failed before the code existed | All pass |
| Frontend | 7 tests failed, and 2 test files couldn't load the missing pages | All pass |

Five backend tests failed once more in the first full run. The mistake was in a test helper: it rejected every decimal number, including a temperature of 0.7. It now checks what it was meant to, that no amount is a number.

### Regression, run locally

| Check | Result |
|---|---|
| Backend tests with real PostgreSQL, in four parallel parts | 1,469 passed |
| Frontend tests | 328 passed |
| Type check, build, Ruff lint and format | Passed |
| Container smoke test, now with exports and a rerun | Passed. Its first run failed because the new check expected JSON without spaces |

### In Chrome, at 1440, 768 and 390 px

The app ran in simulation mode on a disposable copy of the private database. The agent looked at screenshots of these pages, not only at test results.

| Checked | Observed |
|---|---|
| Comparison of the two private live trials, one of each version | Models, verdicts, texts, time, tokens and costs beside each other. The one different verdict is marked. The unknown cost is named |
| Comparison with a retried and with a recovered trial | Second attempts and the reused argument are shown. A recovered trial is offered only after the extra choice |
| Same trial twice, a missing one, a failed one | Refused, each with its own explanation |
| Both downloads | Two valid files with the expected names. Only two reading requests were sent |
| A failed download | Clear message, and nothing else changes |
| Rerun of a simulated trial, with two clicks at once | One request, one new trial, completed. The records of another trial read before and after are identical |
| Rerun of a live trial in simulation mode | Refused with the reason, no start button |
| Keyboard | Arrow keys change tabs. Escape closes the drawer and returns the focus |
| Layout and console | No sideways scrolling. The only console errors were the 404 answers for the trial that was deliberately missing |

**Private data in exports:** six files, four of them from the live trials, contain none of the 27 private values in that database (the provider's request IDs, reviewer IDs and reviewer names). Two earlier tries of this check were invalid, because their query failed and they searched for nothing.

**Original records:** the trials, calls and judgments in `tribunal-live-dev` have the same fingerprints as before the turn. It was only read.

### Not verified

- **A rerun with real models.** Its rules are tested offline, and it uses the same start as any other trial. Nobody has paid for one
- Any of this on the hosted site, which still runs the code of Turn 10
- A real screen reader, Safari, Firefox and physical phones
- That a person finds the comparison clear. That is the owner's to judge

## Turn 11: acceptance and hosted checks (29 December 2026, 13:11 to 13:31)

**The owner accepted Turn 11 and approved DEC-78 to DEC-82.** The narrowing of AC-22 is accepted subject to a new assessment of operational scheduling compatibility in Turn 11.1. The checks below are the agent's, not a human review.

| Step | Observed |
|---|---|
| Before the merge | [Pull request 6](https://github.com/ParthGoel1/TheTribunal_GoT/pull/6) was still at the reviewed `ad9af94` with all checks green, and `main` at `97ff086`. No hosted trial was running |
| Backup | Made at 13:12 and restored into a disposable database with identical records |
| Private material | No case files, credentials or 12-word passages of the case in the merged tree |
| Merge | `f48bd9f`, a merge commit that keeps all five commits |
| GitHub Actions on `main` | [Passed](https://github.com/ParthGoel1/TheTribunal_GoT/actions/runs/52475269302) |
| Render | The new version was seen at 13:14:52. Its script and style files have the same names as the local build. Render's own dashboard wasn't opened |

### On the hosted site

The owner signed in on the site in the app's browser. The agent never saw the code.

| Checked | Observed |
|---|---|
| Public pages, health and storage | Available |
| Private addresses without signing in | 401, including both exports and the rerun |
| Another reviewer's trial, signed in as the owner | 404 for the trial, its case, both exports and the rerun |
| Comparison of the two live trials of 28 December | Opened from the history. Models, verdicts, times, tokens and costs are shown, equal to the records of Turn 10. No winner or merged verdict |
| Both exports of all four live trials | Valid JSON with the expected names and versions. No provider request IDs, no IDs other than the trial's own, no keys or addresses, no human judgment |
| Case text in the exports | The question of the case, by design. Two protocols also hold one sentence of the case each, because a model quoted it. The files must stay private, as the page says |
| Rerun preview | The original models, an estimate of $0.0139 with $0.1159 reserved for Version 2, and $0.0031 with $0.0256 for Version 1 |
| Rerun without a confirmation | Refused with 422, twice. **Start paid rerun was never pressed** |
| Records | Trials, calls, results, judgments, reviewers and budgets had the same fingerprints before the merge and after all checks. $0.0238 of $0.50 is committed |

The files were read through the signed-in page. The download buttons themselves were only pressed locally.

### Two more live trials, found before the merge

They were started from the project owner's account on 29 December, with the code of Turn 10. The agent didn't start them.

| | Version 1, 12:47 | Version 2, 12:51 |
|---|---|---|
| Trial | `cb4ca3d8-5649-46e3-a28f-fc07802f2da7` | `0bcb37b6-581a-45c6-b1a7-8c5806c31d32` |
| Result | **Failed:** seven of eight calls were refused with HTTP 429, without a waiting time from the provider | Completed, 7 results, no retries |
| Cost | $0.00016499 known, seven costs unknown | $0.00808933 |

All four advocates of Version 1 ask the same model at the same provider at almost the same time. Each was asked once more about 17 to 19 seconds later, and only one got an answer. The judges were never asked. This is the first real trial that failed because of rate limits. **Open:** the seven unknown costs count with their reservations until the owner settles them.

## Turn 11.1: a busy model (29 December 2026, until about 13:40)

**An engineering change that arose from the owner's own testing.** The checks below are the agent's. The owner hasn't reviewed them, and nothing was deployed. Branch: `fix/rate-limit-scheduling`. Work began at the committed Turn 11 checkpoint `ad9af94` and was moved up to `main` at `5553272`, which differs only in documents.

**Task, in short:** the owner's live trial `cb4ca3d8-5649-46e3-a28f-fc07802f2da7` failed because seven of eight calls were refused with HTTP 429. After a read-only diagnosis, the owner approved limits for single models, a longer wait, clearer messages, safe reasons for refusals, and separating the schedule from what makes trials comparable. No paid calls, no production changes, no deployment.

**Covers:** FR-05, FR-06, FR-08, FR-11, FR-13, FR-14, FR-18, NFR-01 to NFR-03; AC-04, AC-06, AC-09, AC-13, AC-14, AC-18, AC-22, AC-23. Decisions DEC-83 to DEC-88. The owner approved the last two afterwards.

### The failure, repeated offline

A simulated provider refuses everything for 17 seconds and then takes one call at a time. The texts are invented.

| Policy | Calls | Refused | Result |
|---|---|---|---|
| As it was: four at once, 15 seconds | 8 | 7 | Failed: three advocates without an answer, judges never asked. The same as the real trial |
| Now: one at a time, 30 seconds | 8 | 1 | Completed |

**This shows that the policy handles this shortage, not that a real provider will behave this way.**

### RED and GREEN

| Part | RED | GREEN |
|---|---|---|
| Schedule, retries, reasons | 18 of 23 and 10 of 253 tests failed. The repeated failure passed at once, as it should | All pass |
| Migration, comparison of snapshots | 2 tests failed, and the new test file couldn't be loaded | All pass |
| Interface | 23 of 183 tests failed | All pass |

- **Changed tests:** the expected wait, the newest migration number and two wordings. The test that migrations keep every record now compares the columns that existed before, because `0009` adds one.
- **Do the tests notice a mistake?** Six safeguards were broken on purpose in a copy. Five were noticed. Nothing tested the innermost filter for unknown reasons, so a test was added, and it notices.

### What the tests cover

| Asked for | Checked |
|---|---|
| Limits | 1, 2 and 3 at once; the limit saved with a trial is the one used |
| Version 2 | All four advocates start together, then all three judges, even with limits |
| Independence | Every prompt is identical with and without turns |
| Deadline | Nothing is sent that could pass it. Seven calls of 25 seconds fit even if each is refused once |
| Budget | A refused call keeps its reservation. After a stop, nobody who waits is asked |
| Cancelling | Those who wait are never asked |
| Old trials | Can be rerun and reused with the new schedule, and their records don't change. The app and PostgreSQL agree on every setting |

### Regression, run locally

| Check | Result |
|---|---|
| Backend tests with real PostgreSQL, in six parallel parts | 1,537 passed, 2 skipped |
| Frontend tests, type check, build | 354 passed; both passed |
| Ruff lint and format | Passed |
| Container smoke test | Passed. Only a backend test was added after it |
| Order of deployment, on throwaway databases, below the API | The earlier code reads and runs trials with `0009`. **The new app can't read trials without it.** The rehearsal below found that the earlier app itself refuses new trials |

### In the app's browser

With an invented case, a fake busy model and a throwaway database: the failure message, the rerun notice, a running trial with one role waiting to retry and others waiting for their turn, the progress list at 375 px without sideways scrolling, and a comparison of two schedules. No console errors on the comparison page.

### Not verified

- **Anything with the real provider.** Its capacity can't be guaranteed, and one earlier call was refused although it was the only one running
- The hosted site. The migration was rehearsed later, as described below
- A refusal that forbids a retry is briefly shown as "Waiting to try again" while other roles are still working. The server doesn't report that difference
- When one advocate has failed for good, the others are still asked, as before. That costs time and money for a trial that can't complete

### Rehearsal with a copy of the hosted database

29 December 2026, 13:35 to 13:50, after the owner had approved the pull request and asked for these checks. **The hosted database was only read.** The copies ran on the owner's computer and were deleted afterwards. All model calls used a fake model, and only counts and yes-or-no results were printed.

**Backup:** made at 13:35:17 and restored into a disposable database with identical records.

The copy had 47 trials, 329 roles, 322 calls, 4 human judgments, 4 reviewers and 1 snapshot. Both versions of the app ran with the site's limited account. In the copy only, revoked reviewers could sign in and the daily limit was raised, so that every trial could be read by its owner.

| Step | Saved trials | New trials | Judgments |
|---|---|---|---|
| Turn 11 before the migration | 239 answers, all good | Not tried | Not tried |
| Turn 11 with `0009` (the transition) | **All 239 answers identical** | Refused (503) | Refused (503) |
| Turn 11.1 with `0009` | All readable | Both versions and a rerun completed | Saved |
| Back to Turn 11, after new trials | All readable, also the new ones | Refused (503) | Refused (503) |
| The same after `allow-previous-app` | All readable | Both versions completed | Saved |
| Forward again with `prepare` | All readable | Both versions and a rerun completed | Saved |

| Checked after the migration | Result |
|---|---|
| Rows of all nine tables and both cost views | Identical in every earlier column |
| Snapshots | Content still matches its hash |
| Ownership | 705 requests for other people's trials, all answered 404 |
| Budget | $0.02376256 committed, as before |
| Old live trials | All three completed ones and the failed one can be rerun. The changed schedule is mentioned |
| Answers of the new app | Earlier fields differ only in the settings hash and the version of the protocol, both on purpose |

**The rehearsal found a real problem, which was fixed with tests first.** After one new Version 1 trial, the app of Turn 11 could no longer show that reviewer's history, because the new limit was saved where it accepts no unknown fields. The limit is now saved beside the model entries. Two more things were added: `0009` can be applied again, and `allow-previous-app` lets the earlier app work fully after a rollback.

Two earlier tries of the rehearsal had mistakes in the test program and count for nothing.

**After these changes:** 1,540 backend tests passed and 2 were skipped. The first version of the pull request had passed GitHub Actions at `916893d`.

**Not rehearsed:** Render itself, including its rollback button.

## Turn 11.1, second part: usability (29 December 2026, 13:35 to 13:55)

**Improvements that arose from the owner's own testing.** The checks below are the agent's, not a human review. Nothing was deployed and no paid call was made. Branch: `review/turn-11-1-owner-review`, stacked on `fix/rate-limit-scheduling`. Pre-run commit: `916893d`, later merged with its rollback fix `362c2af`.

**Task, in short:** the owner's instructions for Turn 11.1 cover reliability, a background for newcomers, model guidance, cost explanations and an assessment of the judges' reasoning. A second session had already built the reliability part (above), so this part adds the rest and doesn't repeat it. Decisions DEC-89 to DEC-92, all proposed. **Covers:** FR-01, FR-04, FR-11, NFR-02, NFR-03, NFR-05; AC-01.

**Status of the live trials:** the owner confirmed that both extra trials of 29 December were theirs. The seven unknown charges stay reserved. That the provider was short of capacity remains a hypothesis.

### RED and GREEN

| Part | RED | GREEN |
|---|---|---|
| Background | 11 of 12 backend tests and 1 interface test failed. The one that passed checks that signed-out visitors get nothing | All pass |
| Names, costs, progress words | 22 interface tests failed and one file couldn't be loaded | All pass |

**A regression found by the full run:** one earlier test expected `GET /api/case` and a trial's own case to be equal. They now differ by the background, on purpose. The test was changed to demand exactly that.

### Regression, run locally

| Check | Result |
|---|---|
| Backend tests with real PostgreSQL, in four parallel parts | 1,554 passed and 1 failed (above). After the change, its file and the background tests passed again: 49 |
| Frontend tests, type check, build | 379 passed; both passed |
| Ruff lint and format; container smoke test | Passed |

### In a browser

Headless Chrome at 1440, 1024 and 390 pixels, with the real app and OpenRouter client, **a simulated provider** and a disposable database. Seen: the briefing with the background closed and open, both setups, a trial with one participant waiting to retry and three waiting for their turn, a Version 2 trial with four advocates at work together, a completed trial with its details, the rerun drawer, and a trial in which every call was refused. No sideways scrolling, no console errors, and no axe violations on the eight kinds of page that were checked with it. The background opens with the keyboard. A missing gap between its paragraphs was found by looking and fixed.

### Sources of the model descriptions

The makers' own pages, read on 29 December 2026: the model cards of `gpt-oss-120b`, `Qwen3-235B-A22B-Instruct-2507`, `Mistral-Small-3.2-24B-Instruct-2506` and `DeepSeek-V4-Flash` on Hugging Face, OpenAI's page for GPT-6 Luna, and Google's pages for both Gemini models. For Gemini 3 Flash, "reason through several steps" follows OpenRouter's description, because Google's text page gave little more than the name.

### Limits

- The background has 198 words. It follows the charge sheet and the profiles, except for its first paragraph about Westeros, which is general knowledge of the series. The owner approved the approach and asked for a neutral, accurate opening. The agent rewrote it, and the label "It isn’t evidence" now comes before the text. The owner still has to read the final 198 words
- The background isn't on the hosted site. It needs a secret file there (`docs/hosting.md`)
- Not checked: a real screen reader, Safari, Firefox, and any real provider
- The judges' prompts and formats are unchanged. The assessment, and a limitation that the owner found in a real judgment, are in `docs/assessment-judge-output.md`

## Turn 11.1 deployment and Turn 12 submission audit (29 December 2026, started 13:52)

**Task, in short:** the owner approved DEC-89 to DEC-92, deferred the judge changes, and asked to deploy both parts of Turn 11.1 and then audit the submission without new features, paid calls, budget changes or changes to old records. The checks are the agents', not a human review. Pre-run commits: `362c2af` for the first deployment, `5357b00` for the rest.

### Deployment of the first part (pull request 7)

Done and reported by the session that built it. This session confirmed the migration, the merge and the unchanged tables itself.

| Step | Observed |
|---|---|
| Before | Checks green at `362c2af`, no running trial, database at `0008` |
| Backup | `tribunal-hosted-20261229-135248.dump`, restored with identical records |
| Migration | `0009` was started at 13:53:22. Every earlier column stayed identical |
| Merge | 13:54:08, `dd6c32b`. The new version answered at 13:54:50, so new trials and judgments were refused for at most about 90 seconds |
| GitHub Actions on `main` | Passed |
| Merged code with the hosted records, only reading | All 47 trials and both exports of each were readable, and 4 judgments. 47 of 47 reads by another reviewer were refused. All 4 live trials can be rerun |

### Deployment of the second part (pull request 8)

| Step | Observed |
|---|---|
| Difference to `main` | Only the usability part: no migration, prompt, format, model, budget or pipeline change |
| Checks at `fbcd829` | Passed: 1,553 backend tests (2 skipped), 379 interface tests, the container test |
| Before the merge | No running trial |
| Merge | 14:09, `3fdc514`, a merge commit with the tested files. A first try was refused because the agent had mistyped the expected commit |
| Render | The new version was seen at 14:10:16 |
| Records | All tables identical before and after |
| Site | Pages and health answer, private addresses 401, a wrong code 401, a request from another site 403. No sideways scrolling at 390 pixels. The background's text isn't in the public script |

**Not checked after either deployment:** anything behind sign-in, because nobody signed in. The new waiting policy with the real provider.

### The audit

The result is in [submission-audit.md](submission-audit.md). The search of the Git history covered all branches. A first run reported 26 matching passages; they came from the invented test case, whose texts are quoted here on purpose, and without that trial there were none.

**One defect was found:** the hosted page promised samples that it hides while real models are on. RED: 1 of 35 tests in `StartTrial.test.tsx` failed. GREEN: all 381 interface tests pass, and the build succeeds. The message shown when sign-in is unavailable had the same mistake and was corrected too, without a test of its own.

**An unreliable test was found and corrected.** On the audit's pull request, `test_runner_stops_when_its_trial_was_settled_elsewhere` failed once on GitHub, although the pull request changed no backend code and the same test had passed on `main`. Its helper asked PostgreSQL to end the other sessions but didn't wait until they had. For a moment they still held their claim, so the app rightly refused to settle the trial. Measured without a pause between the two steps: still held in 60 of 60 tries, and in 0 of 60 once the helper waits. The app wasn't changed.

## Final Version 1 trial, backup and evaluator guide (29 December 2026, 15:22 to 15:42)

**Task, in short:** the owner approved one exception to DEC-94: a single hosted Version 1 trial, which they ran themselves. Afterwards the agent checked its records without reading any answer, made a backup and updated the documents. No application code changed. Pre-run commit: `8a464f7`.

**The first start was refused** by the limit of five paid trials in 24 hours, before any call. With the owner's approval the agent raised the limit to 6 at 15:24 and set it back to 5 at 15:41. The budget stayed at $0.50. The refusal says "Try again tomorrow", although the limit covers the last 24 hours. This wording is a known small inaccuracy; it wasn't changed.

| Checked | Observed |
|---|---|
| Trial | `d31eb3aa-8245-46bf-a11a-2109083b90cf`, Version 1, started 15:36:43, completed after 203.7 seconds |
| Participants | All seven succeeded with fresh answers. Reuse was off |
| Identity | All seven answers name `openai/gpt-oss-120b` and DeepInfra, as requested |
| Attempts | Seven calls, one for each role. All ended with status 200 and a complete answer. No retry |
| Schedule | One call at a time, as configured. No judge was asked before the fourth argument was accepted |
| Time of single calls | 17.6 to 47.9 seconds |
| Cost | $0.00131342, reported for all seven calls. Estimated $0.00307819, reserved $0.02563232 |
| Budget afterwards | $0.0331 committed, $0.4669 left |

**No rate limit occurred.** The trial shows that Version 1 works on the site with calls that take turns. It doesn't test the 30-second wait or the retry after a refusal with a real provider, and one success doesn't prove that turns prevent refusals.

**Backup:** `tribunal-hosted-20261229-154211.dump`, made after the trial and restored into a disposable database with identical records. It is private and outside the repository.

**Not checked:** the quality of the answers, which is the owner's to judge, and OpenRouter's own bill.

### Final documents (29 December 2026, from 15:44)

- **The owner's review:** the owner added assessments of Jon Snow and Daenerys. The agent didn't write or change them.
- **The owner's reflection,** [engineering-decisions.md](engineering-decisions.md): the owner wrote it with help from ChatGPT, as it says. The agent compared it with these records and reported four points. On the owner's approval it then edited three passages: which rules came from the course, the exact conditions of A7-02, and the Version 1 trial of 15:36. The owner confirmed the fourth, a personal recollection that no record shows.
- **README:** a guide for the evaluator, and the owner's section on engineering decisions.
