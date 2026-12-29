# Tribunal — Engineering decisions and reflection

**Parth Goel · 29 December 2026**

I wanted to see whether someone who had never watched *Game of Thrones* could read the evidence, understand why three judges disagreed and come to a decision of their own. I was that reader. By the end, I was still undecided about Jon Snow. I could, however, explain what evidence would change my mind. That became my most useful test of the application.

Claude Code wrote most of the implementation and ran most of the technical checks. I set the scope, reviewed proposals, decided when to proceed with live calls and tried the application myself. ChatGPT helped me discuss the arguments and draft this retrospective from those conversations and the project records. The links below point to the earlier records so that a reader can distinguish what was decided at the time from what I learned afterwards.

## 1. What I settled before implementation

The course set the main rules. One version uses one model for all seven roles, and the other uses a different model for each role. Both must use the same case and the same participant profiles. Each advocate works separately. All three judges receive the four arguments, none receives another judge’s ruling, and their verdicts are never merged.

I considered these rules important for two reasons. If the case, the participants’ instructions or the evidence also changed between versions, I would have trouble explaining any difference in the results. The interface keeps the judgments separate because I wanted the reader to weigh the reasons. A majority tally would give the reader an easy way to skip that work.

I broke the build into stages so I could check the case and roles, then the trial workflow and storage, before spending money on model calls. I also wanted to know what would happen when only part of a trial worked. That question ended up mattering more than I expected.

[Project specification](../spec.md) · [Development record](verification.md)

## 2. What I took from two earlier implementations

I looked at [Shlomi Hazan’s Tribunal](https://github.com/Shlomi-Hazan/ase26-the-tribunal) and [guycn1’s Tribunal](https://github.com/guycn1/tribunal) during planning. The useful exercise was to ask how my own design would handle situations their projects brought to my attention.

| Question I took into the design | Decision in Tribunal |
| --- | --- |
| What if two requests try to start a trial at once? | Have the database enforce one unfinished trial per reviewer, even if both requests reach the server. |
| What if the browser closes halfway through? | Run the work on the server and save progress so the reviewer can return through history. |
| What if the first attempt fails and the second succeeds? | Keep both attempts. A successful answer should not hide a failure or an uncertain charge. |
| What if there is enough money for the estimated cost but little room for retries? | Check the budget before starting and reserve funds for the trial. Keep the estimate, reservation and reported cost separate. |

I used these projects as references. One boundary I kept was that a busy model could not quietly be replaced by another. If I chose a model to play all seven roles, I needed to know whether that was what actually ran.

[External references and design decisions](decisions.md#external-references)

## 3. When an audit changed the plan

After Turn 7, I had a working trial flow and could have moved on to live integration. I asked for a separate audit and then approved an intermediate repair stage, Turn 7.5. I asked the agent to reproduce the defects first, using real PostgreSQL and simulated models.

One finding made the risk concrete. A slow but healthy trial could be treated as interrupted, allowing a second paid trial to start while the first was still working. This needed two server processes, as during a deployment, and a dropped database connection in the one running the trial. The audit found it before the project had made any paid model call. A normal demonstration in one browser would have missed that. For this finding, A7-02, the agent recorded 11 failures and two passes before the fix. All 13 checks passed afterwards.

I relied on the agent’s technical evidence here. My decision was to delay live integration until the failure could be reproduced and the repair checked. I would use that approach again whenever a bug could cause a second charge.

[Turn 7 audit](audit-turn-7.md) · [Repair evidence](remediation-turn-7-5.md)

## 4. What a failed live trial taught me

At 12:47 IST on 29 December, my hosted Version 1 trial returned one usable argument. Seven of eight attempts were rate-limited. The application kept the one answer and stopped before asking the judges. Version 2 worked shortly afterwards.

I initially wondered whether work on the next release had interfered. The recorded timings gave me a better explanation. Four advocates had contacted the same model almost together, and their retries were clustered within a few seconds. The records could establish that pattern. They could not establish why the provider refused the requests.

I accepted a slower Version 1. GPT-OSS 120B now handles one role at a time within the trial. When the service gives no retry delay, the application waits 30 seconds plus a small random delay. Different models can still work in parallel.

The simulated replay completed with one refusal under the new policy. That gave me evidence about our scheduling. Whether the provider would accept the next real request remained outside our control.

At 15:36 the same day, I ran one more hosted Version 1 trial with the new schedule. All seven roles succeeded on their first attempt, one at a time, in 3 minutes and 24 seconds. This shows that the schedule works on the live site. The provider refused nothing, so the 30-second wait and the retry after a real rate limit remain untested.

[Scheduling decisions DEC-83 and DEC-84](decisions.md) · [Verification record](verification.md)

## 5. Where my own review changed the product

I could select a model, but I could not explain why I would choose one over another. I also had to ask whether the reserved amount was a ceiling. I asked for one sentence of guidance per model and a plain explanation of each cost. The reservation is money the application sets aside while the actual charge is uncertain. It cannot guarantee the provider’s final bill.

I also asked for an optional introduction to the story. I wanted enough context to follow the relationships without giving the judges additional evidence.

The more important issue appeared in Judge A’s reasoning. In one answer, the supposed doubt would have strengthened the existing verdict. A later answer gave a condition that could genuinely challenge it. Both could pass the same format checks. I also found Judge B more certain about future harm than I was.

I considered asking judges for a short justification and a sharper explanation of what would reverse their verdict. I deferred those changes because changing the prompts and output format would affect reruns of earlier trials and require fresh evaluation. The weakness remains. My next improvement would be to let readers trace claims to numbered facts and distinguish predictions from observations.

[My review of sampled answers](owner-review.md) · [Judge output assessment](assessment-judge-output.md)

## 6. What I would do differently

I compressed too much work into 28 December. The commit history records many small steps, but it gives a reader little insight into how closely I examined some large changes before accepting them. I would start with a smaller end-to-end version earlier, leave more time between implementation and review, and record one concrete check of my own on each major pull request.

The most useful checks were the ones where I could say what would change my decision. A second trial starting while the first was alive meant delaying paid integration. A judge giving a doubt that supported its own verdict meant looking beyond the automated tests. I would define those checks earlier next time.
