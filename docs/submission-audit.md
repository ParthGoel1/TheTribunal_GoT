# Submission audit (Turn 12)

Made by the coding agent on 29 December 2026, for `main` at `3fdc514` and the hosted site running it. **It is not a human review.** No paid call was made, and no trial, judgment or budget was changed. Features are frozen (DEC-94).

**Updated the same day, after 15:06,** for the final application code at `1897715`: the owner's review, access, the budget, the newest trial and the corrected text on the site. The [checks at that commit](https://github.com/ParthGoel1/TheTribunal_GoT/actions/runs/52486906038) passed with 1,553 backend tests (2 skipped), 381 interface tests and the container test.

"Tests" means automated tests with a simulated provider. All of them passed on GitHub Actions for `fbcd829`, whose files are identical to `3fdc514`: 1,553 backend tests with real PostgreSQL (2 skipped), 379 interface tests and the container test. "Live" means real trials that the owner started.

## Acceptance criteria

| ID | Result | Evidence |
|---|---|---|
| AC-01 One case, seven profiles | Met | Tests. The hosted case equaled the approved files (Turn 10) |
| AC-02 Version 1 setup | Met | Tests; live trials |
| AC-03 Version 2 setup | Met | Tests; live trials with seven different models |
| AC-04 Same prompts in both versions | Met | Tests |
| AC-05 Saved before the first call | Met | Tests; hosted starts were accepted in under a second |
| AC-06 Advocates are independent | Met | Tests |
| AC-07 Judges wait and are independent | Met | Tests |
| AC-08 Output format | Met, for form only | Tests. Whether the content does what it should needs a person |
| AC-09 Retries and failures | Met | Tests. A real provider's refusals were handled as designed on 29 December |
| AC-10 Seven results, three verdicts, none combined | Met | Tests; live trials |
| AC-11 Every attempt recorded, costs honest | Met | Tests; live. Seven real charges are unknown and are shown as unknown |
| AC-12 Replay without a model | Met | Tests; hosted replay left the number of calls unchanged |
| AC-13 Rerun | Met by tests | The hosted preview works. Nobody has run a rerun with real models |
| AC-14 Comparison | Met | Tests; both live trials of 28 December were compared on the site |
| AC-15 Human judgment | Met | Tests; saved and edited on the site (Turn 10) |
| AC-16 Exports | Met | Tests; the exports of all four live trials were checked on the site (Turn 11) |
| AC-17 Access, limits, privacy | Met | Tests; hosted checks with several reviewers |
| AC-18 Interrupted trials | Met | Tests; one was settled on the site |
| AC-19 The whole journey in a browser | Met in Chrome | Not checked: Safari, Firefox, a real screen reader, physical phones |
| AC-20 Hosted, with one live trial of each version | Met | Live trials `4c97b684…` (Version 1) and `e3cbd20e…` (Version 2) of 28 December, verified from their records |
| AC-21 Public, honest repository | Met | Real history, specification, decisions and evidence. The owner's own review is in [owner-review.md](owner-review.md) (A7-18). The agent didn't write or certify it. On the owner's instruction it corrected one line, the build tested, from the owner's account, the deployment record and trial timings |
| AC-22 Exact snapshots | Met as revised | Tests. DEC-80 and DEC-86 narrow it: a rerun after a change of case, prompts, format or models is refused |
| AC-23 Reused arguments | Met | Tests; shown on the site with the simulated model |
| AC-24 Failed saves | Met | Tests, including a killed database |
| AC-25 Publication | **Not met; deferred by the owner** | DEC-77. No trial is public |
| AC-26 Same history after a new sign-in | Met | Tests; hosted checks |
| AC-27 Costs kept apart, limits enforced | Met | Tests; live. PostgreSQL enforces the limit |

**The semantic evaluation in section 12 of the [specification](../spec.md) covers samples only.** The owner assessed answers of Tyrion, Grey Worm and the three judges, with reasons, in [owner-review.md](owner-review.md). It has no ratings for Jon Snow or Daenerys, and doesn't name the trials. One run of each version shows that both work; it doesn't compare models.

## Security and privacy

| Checked on 29 December 2026 | Result |
|---|---|
| Official case and background in the whole Git history, all branches, as passages of 12 words | None |
| Model answers about the official case, as passages of 10 words | None. Some answers about an invented test case are quoted on purpose |
| Keys, tokens, private keys and database addresses in the history | None. Only placeholders and invented test values |
| Private files ever tracked | None. Commits use GitHub's private address |
| Known vulnerabilities in dependencies (`pip-audit`, `npm audit`) | None |
| Private addresses on the site without signing in | 401. A wrong code gets 401, a request from another site 403 |
| Protective headers | HTTPS only, content policy, no framing, no type guessing |
| Background text in the public script | Not present |
| Hosted records before and after the merge of pull request 8 | Identical |

## Access for the course instructor

- **Their reviewer exists and is active,** without trials so far. The owner sends the code privately. The three test reviewers are revoked.
- A new reviewer's history is empty, because every reviewer sees only their own trials. To see a real trial, they must start one, which costs a little of the remaining $0.4683. A Version 1 trial reserves about $0.026 and a Version 2 trial about $0.116; the first ones cost $0.0013 and $0.0080.
- Each reviewer can start five paid trials in 24 hours, and one trial runs at a time.
- They need no key and install nothing. [hosting.md](hosting.md) explains codes.

## Found and corrected

**The site promised visitors samples that it doesn't offer.** With real models switched on, public samples are hidden, but the text still said "look at sample results", and the README said the same. A test failed first, then the text was corrected. It is on the site: the public script there is identical to a build of `1897715`.

## Remaining limits

- **Judgments can be formally right and still weak.** The owner found a "doubt that could change the verdict" that couldn't have changed it ([details](assessment-judge-output.md)). Changes to the judges' prompts are deferred (DEC-93).
- **The new waiting policy for a busy model hasn't been confirmed with a real refusal.** That the failed trial of 29 December was caused by a shortage of capacity is a hypothesis.
- Six live trials with the official case completed and one failed: two private ones on the owner's computer and five on the site. Ten was a target, not a quota (DEC-94). The newest, `a541493b…` (Version 2), was started from the owner's account at 14:44 on Turn 11.1. Its metadata shows seven successful calls without retries, for $0.0080. Its answers weren't read. The latest backup, from 13:52, doesn't contain it.
- The agents haven't signed in on the site since the deployments of Turn 11.1. Its records and the merged code were checked together, but only from the owner's computer.
- A cold start of the free service was probably seen once: at 15:05 the first answer took 27.7 seconds. The cause wasn't confirmed. The first visit can take about a minute.
- The free database expires on 27 January 2027.
- The course instructor hasn't explicitly confirmed that the official case may be hosted behind sign-in. That was the owner's decision (DEC-71).
