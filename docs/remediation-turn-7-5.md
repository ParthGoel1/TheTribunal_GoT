# Remediation of the Turn 7 audit

[audit-turn-7.md](audit-turn-7.md) is the original report and stays unchanged. This document records what was done about it.

## Accepted scope (28 December 2026)

The owner accepted the audit, its revised roadmap and the current architecture, and approved Turn 7.5 with this scope:

| Finding | Original severity | Status |
|---|---|---|
| A7-01 Unusual metadata loses a paid reply | High | Open |
| A7-02 A healthy trial can be ended by another process | Medium | Open |
| A7-03 A frozen database connection blocks a trial | Medium | Open |
| A7-13 One unexpected error stops reconciliation | Medium | Open |
| A7-15 A finished trial's record can still change | Medium | Open |
| A7-14 No continuous integration | Medium | Open |
| A7-19 Approvals are recorded inconsistently | Medium | Open |
| A7-18 Little evidence of independent human verification | Medium | Owner action |

**Deferred by the owner:** OpenRouter, the full budget guard and provider accounting, human judgment, comparison and exports, rerun from a snapshot, hosting changes, sign-in behind a proxy, large refactoring, and new frameworks or queues.
