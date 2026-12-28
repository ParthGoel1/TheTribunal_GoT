# Remediation of the Turn 7 audit

[audit-turn-7.md](audit-turn-7.md) is the original report and stays unchanged. This document records what was done about it.

## Accepted scope (28 December 2026)

The owner accepted the audit, its revised roadmap and the current architecture, and approved Turn 7.5 with this scope:

A7-01, 02, 03, 13, 14, 15 and 19, with A7-18 left to the owner.

**Deferred by the owner:** OpenRouter, the full budget guard and provider accounting, human judgment, comparison and exports, rerun from a snapshot, hosting changes, sign-in behind a proxy, large refactoring, and new frameworks or queues.

## Result

"Reproduced" means a new test failed on the old code for the expected reason. All tests use real PostgreSQL and a fake model.

| Finding | Severity | Status | Commit |
|---|---|---|---|
| A7-01 Unusual metadata loses a paid reply | High | **Resolved** | `953c3a1` |
| A7-02 A healthy trial can be ended by another process | Medium | **Resolved**, within the limits below | `aa32f34` |
| A7-03 A frozen database connection blocks a trial | Medium | **Resolved** | `0db67a1` |
| A7-13 One unexpected error stops reconciliation | Medium | **Resolved** | `cfff3ab` |
| A7-15 A finished trial's record can still change | Medium | **Resolved** | `fcd70ee` |
| A7-14 No continuous integration | Medium | **Partly resolved**: built and rehearsed locally, not yet run on GitHub; browser journey deferred | `a61685e` |
| A7-19 Approvals are recorded inconsistently | Medium | **Resolved**; uncertain approvals are marked | The commit containing this table |
| A7-18 Little evidence of independent human verification | Medium | **Open: owner action** | None |

### A7-01
- **Reproduced:** 43 of 44 new checks failed. Negative, oversized, non-finite and wrongly typed values were kept or broke the save, and a permanent refusal was repeated.
- **Correction:** `CallDetails` in `journal.py` turns unusable values into unknown and rounds costs up. `execution.py` repeats only temporary failures. If PostgreSQL still refuses a reply's details, its text is saved alone.
- **Regression tests:** `test_reply_details.py`.
- **Remaining:** a wrong but plausible value can't be recognized. A cost up to $999,999 is accepted, so the budget guard needs its own check.

### A7-02
- **Reproduced:** with a separate process and dropped connections, a healthy paid trial became `failed`, and a second paid trial was admitted.
- **Correction:** `reconcile_trial` waits until the last call must have ended, using the trial's own timeout and a one-minute margin. The trial, and so the paid slot, stays active until then.
- **Regression tests:** `test_lost_claims.py`; also `test_crash.py`, `test_trial_api.py` and the smoke test.
- **Remaining:** a provider may keep working, and charging, after the app stops waiting. After a crash or restart a reviewer waits up to about three minutes. A long storage failure together with a lost lock can still end a trial early, without repeating a call.

### A7-03
- **Reproduced:** with PostgreSQL paused, or a lock held by someone else, three tests hung until they were stopped after 45 seconds.
- **Correction:** limits in PostgreSQL and in the client, keepalives on both sides, and a 40-second limit on repeated saves (`database.py`, `execution.py`). The values are explained in [database.md](database.md).
- **Regression tests:** `test_database_limits.py`, with a really paused server.
- **Remaining:** an operation with several slow statements can take longer than one limit, but never forever. A vanished network was not simulated; only a frozen server, dropped connections and a killed server were.

### A7-13
- **Reproduced:** all eight new tests failed; the task ended after one error.
- **Correction:** the loop and each trial catch every ordinary exception and log only its type.
- **Regression tests:** `test_reconciliation.py`, including a clean stop.
- **Remaining:** repeated errors are only logged. Alerts belong to hosting.

### A7-15
- **Reproduced:** a late reply was accepted into a finished trial's attempt.
- **Correction:** migration `0004` makes attempts of finished trials unchangeable, and adds the append-only `call_addenda` table and the `call_costs` view.
- **Regression tests:** `test_call_addenda.py`, including records made before the migration.
- **Remaining:** attempts changed before this migration can't be recognized, and stay as they are. Corrections are not shown in the interface or API yet.

### A7-14
- **Done:** `.github/workflows/ci.yml` with three jobs. `frontend/src/dev-proxy.test.js` covers the development sign-in fix, and fails when the old setting is put back.
- **Evidence:** every command in the workflow passed in a fresh clone without the private files.
- **Remaining:** GitHub itself has not run it, because nothing was pushed. The two checks of the real case are skipped there. An automated browser journey was deferred by the owner.

### A7-19
- **Done:** a status table with dates and evidence in [decisions.md](decisions.md). Original entries were not reworded. DEC-17 to DEC-19 are marked uncertain.
- **Evidence:** compared with each review status in [verification.md](verification.md). There is no automated test for this.

### A7-18
Only the owner can resolve this, in `docs/owner-review.md`. The agent has not created or written that file.
