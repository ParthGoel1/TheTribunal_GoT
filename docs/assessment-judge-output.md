# Assessment: plainer judgments (Turn 11.1, section 6)

**Nothing here is built, and the owner has deferred both changes (DEC-93).** Prompts and output formats are unchanged. The agent wrote this on 29 December 2026.

## What the owner found

These are the owner's observations from testing the hosted site, not findings of the agent:

- A judgment opens with a philosophical principle, which is hard to follow for a general reader.
- **In one hosted trial, Judge A's "doubt that could change the verdict" couldn't have changed it.** The verdict was NOT JUSTIFIED, and the condition the judge named would have supported that verdict further instead of reversing it.

**The second one is a known limitation.** The app checks that a judgment has every part in the right form. It can't check whether the content does what the part asks for. So a reader has to judge whether a doubt is a real one. The case pack does tell judges to name the assumption that would most likely flip their verdict, but a model can still get it wrong. The saved judgment is not corrected.

## The two proposals

1. **"Why this verdict?"** Each judge adds 30 to 50 words in plain English that say what decided the case. The page shows it directly under the verdict.
2. **A real doubt.** The judge must name an assumption that would reverse *this* verdict if it were wrong, and say which way.

Both come from the judge's existing call. No extra call is needed.

## What the change would affect

| Question | Finding |
|---|---|
| The official format | The case pack prescribes five parts of a judgment. The doubt is already one of them, with nearly the meaning proposed here. The plain justification would be a **sixth part that the pack doesn't ask for**. The case files would stay unchanged |
| Structured output | One more text field is a small change. New calls must require it, because strict formats need every field |
| Saved judgments | **The main risk.** The app checks a saved judgment against today's format each time it is opened. A new required field would make every earlier trial impossible to open. Saved judgments therefore need their own, older format. They must never be filled in afterwards |
| Prompts and snapshots | The wording and the format are both part of the snapshot, so new trials get new hashes. This is correct: the judges are asked something else |
| Comparison | Still possible. The page already says when prompts or formats differ |
| Rerun and reuse | **Every earlier trial could no longer be rerun, and its arguments could no longer be reused.** Unlike a schedule, this change affects what the judges are asked, so the exception in DEC-86 must not cover it |
| Cost | About $0.0001 more for a Version 1 trial and $0.0003 for Version 2. The reservation grows by about $0.0001 and $0.0007. Calculated from the approved prices for 70 more tokens per judge and 520 more bytes of instructions |
| Length | Asking for 30 to 50 words is safe. **Refusing anything outside it is not**, because that costs a retry or the whole trial. A generous upper limit of 80 words is enough |
| Neutrality | The instruction must not suggest a verdict, mention the other judges or ask for agreement |
| Quality | Tests with a fake model can't show whether the texts get better. Only live trials and a person can |

## Recommendation before the decision

**Do both, together, in one small change, and before the ten trials of Turn 12.** A change after them would leave two formats in the evaluation. If there is no time for it before Turn 12, leave it out: the present judgments contain every part the case pack requires.

Suggested wording, for approval:

- `plain_reason`: "30 to 50 words in plain English for a reader without legal or philosophical training: the consideration that decided your verdict"
- `doubt`: "one uncertain fact or assumption that would reverse your verdict if it were wrong, and why. Not a general reservation"

Order on the page: verdict, why this verdict, governing principle, detailed reasoning with its evidence, strongest objection, response, doubt. Apart from the new part, the page already has this order.

**Work:** a second judge format for old records, the prompt, exports, the page, the comparison and tests. No migration. It is smaller than either part of Turn 11.1. The owner would then need to run one paid trial of each version to see real results.
