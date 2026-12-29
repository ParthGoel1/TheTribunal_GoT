# Turn 11 plan: comparison, exports, rerun and publication

**Status: approved on 29 December 2026 with a changed scope.** Final deadline: 29 December 2026, 23:55 IST. The plan below is kept as it was proposed. What applies instead:

- **Parts 1 to 3 are approved.** Part 4, publication, is deferred by the owner (DEC-77).
- **Rerun:** also refused if the case has changed since the original trial (DEC-80). The plan wanted to run the old case.
- **How it is built:** the browser compares two trials read from the existing endpoint. New are `GET /api/trials/{id}/protocol`, `GET /api/trials/{id}/ledger`, and `GET` and `POST /api/trials/{id}/rerun`. No migration, and no new right for the hosted site's account.
- **Not in this turn:** merging, deploying, paid calls, or any change to the hosted site.

## Order

The most valuable and least risky parts come first. Each part is complete by itself, so work can stop after any of them.

| Part | What a reviewer gets | Main work | Gate |
|---|---|---|---|
| 1. Comparison | Choose two completed trials in the history and see them side by side: each role's model, argument or verdict, time and cost | A page that reads two stored trials. Warnings for different case versions, settings or modes, unknown costs and reused arguments. No winner, no merged verdict | AC-14 |
| 2. Exports | Download a trial's protocol and its list of calls as JSON | Two reading endpoints, only for the trial's owner. Without secrets, reviewer identity or sessions | AC-16 |
| 3. Rerun | Start the same setup again as a new trial, after a confirmation that shows the cost | Use the case from the original snapshot, with the same budget and start rules. The original stays untouched | AC-13, AC-22 |
| 4. Publication | The project owner can make a completed trial public and take it back | An owner-only switch, a public list and a public page without judgments or identities | AC-25 |

## Decisions for the owner

| Question | Recommendation | Why |
|---|---|---|
| What if a trial's prompts or models are no longer the current ones? | Refuse the rerun and say why. Never substitute | Rebuilding old prompt code is much more work. Prompts have been frozen since the live trials. A changed case still works, because it is read from the snapshot |
| May the human judgment be exported? | Leave it out, and say so in the file | The specification keeps it private unless its owner exports it on purpose |
| What may a public page show? | Verdicts, models, time and cost, but **no case text, arguments or reasoning** | Arguments can quote the official case, which DEC-71 keeps off public pages |
| What if time runs short? | Drop part 4 first, then part 3 | They depend most on permissions and paid calls. Dropping a required part is the owner's decision and would be recorded |

## Rules

- Tests first, with the fake model and invented cases. **No paid calls by the agent.** A live rerun is the owner's own action, within the $0.50 budget.
- No changes to prompts, model assignments or the trial pipeline's behavior, except where a rerun gets its case.
- No new migration is expected, because the column for publication exists. The site's limited account may need one more right. That would be set with `tools.hosted prepare`, after a backup.
- One branch and one pull request. The owner approves the merge, which deploys the site. Not during a running trial.

## Checks before the handoff

- All backend and frontend tests, the container test, and Chrome at 1440 and 390 px
- Negative cases: another reviewer's trials, unfinished trials, a changed snapshot, a refused budget, and public access to an unpublished trial
- On the hosted site: comparison and exports of the two live trials, by the owner. The agent has no access of its own there

## Left for Turn 12

More live trials if the owner wants them (ten is a target, not a quota), the owner's own evaluation of the answers, a cold start, Safari, Firefox and a screen reader, and the final check of every criterion.
