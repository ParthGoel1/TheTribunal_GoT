# Tribunal — Independent owner review

**Reviewer** Parth Goel  
**Date** 29 December 2026  
**Environment** Hosted Render application with live inference  
**Build tested** Turn 10 for the initial functional testing. I later reviewed additional responses, including the later Judge A sample, which came from a trial on Turn 11.1. I did not capture the exact deployed commit during testing.

I used the application myself. I discussed the arguments with ChatGPT afterwards, and it helped draft this account from my observations. I distinguish my own experience from the coding agent's follow-up checks below.

## What I tested

I wanted to know whether someone who had never watched *Game of Thrones* could understand the case, run both configurations and reach a decision. I was a useful test case for that last part because I had never watched the series.

| Test | Expected behaviour | What I observed | Result |
|---|---|---|---|
| First visit and sign-in | Reach the briefing using my access code | The first load was slow. Once the page opened, the purpose was clear and signing in was straightforward. I did not time the delay or confirm its cause. | Pass |
| Case briefing | Find the question, evidence rules and participants | The facts and restrictions were clear. I could find New trial at the top. I needed more context about the relationships between the characters. | Pass with a usability issue |
| Configuration | Understand the difference between versions and select models | The role assignments and argument reuse option were clear. I had little basis for choosing between unfamiliar models and initially took the reservation to be a spending ceiling. | Pass with usability issues |
| Version 1 at 12:47 IST | Obtain four arguments and three judgments | Seven of eight attempts were rate-limited. Only one advocate returned a result in 40.9 seconds. | Fail |
| Handling the failed trial | Show the failure and preserve partial work | The page retained the successful argument, marked all three judges as unasked and prevented a human judgment on incomplete results. | Pass |
| Version 2 | Obtain results from seven distinct models | The trial completed. I could review four opposing arguments and three separate judgments. | Pass |

The failed run and its handling deserve separate assessments. As a reviewer, I could not finish the task I came to do. I could still tell exactly where the trial stopped. The rate-limit messages alone did not establish why the provider refused the calls.

## My assessment of the answers

I focused on whether the reasoning supported each conclusion. I used **uncertain** where I could not establish a claim from the material I reviewed. ChatGPT suggested the criterion ratings and flagged the specific evidence gaps for my review. These are observations about individual responses. I cannot rank the models from this sample.

| Sample and criterion | Assessment | Reason |
|---|---|---|
| Jon Snow — establishing danger and necessity | Pass | I found his argument about the danger to civilians convincing. Daenerys did not need to pose an immediate threat to Jon personally for intervention to be justified. Her actions against civilians after surrender carried considerable weight for me. However, I was less convinced that killing her was the only available intervention. |
| Tyrion — weighing consequences | Pass | I found his argument the most persuasive because it forced me to consider the civilian cost of waiting. |
| Tyrion — support for necessity | Fail | He treated the failure of every peaceful option as established. I could see evidence of an appeal for mercy, but that did not settle whether restraint was feasible. |
| Daenerys Targaryen — authority and political motivation | Uncertain (leaning towards fail) | I found some merit in her argument that Jon lacked the authority to execute her. However, she concentrated too heavily on the absence of an immediate threat to Jon himself, leaving the danger to others inadequately addressed. Her suggestion that Jon used his competing claim to the throne to justify the killing also seemed insufficiently supported. I had not watched the series and could not assess additional context independently. |
| Grey Worm — response to the defence | Uncertain | The danger of political instability mattered to me. His emphasis on Jon's personal safety left the threat to other people largely unanswered. That distinction became clearer in the follow-up discussion. |
| Judge A — applying the assigned principle | Pass | I could follow the objection to one person assuming the power to execute a ruler. I found the treatment of an emergency too simplistic. |
| Judge A — verdict-changing doubt | Fail in an earlier answer, pass in the later sample | The earlier condition made the existing verdict stronger. The later answer considered whether an unavoidable, imminent massacre might change the ruling. |
| Judge B — weighing uncertain outcomes | Uncertain | I agreed that consequences mattered. I was less confident than the judge about the likelihood and timing of another massacre compared with the harm a succession conflict could cause. |
| Judge C — separating prediction from fact | Fail | The argument about restoring political participation was interesting. The certainty attached to future violence went beyond what I thought the evidence established. |

## My decision and rationale

**Undecided, leaning towards justified.** I initially leaned towards killing Daenerys being justified. Continuing to kill civilians after surrender carried more weight for me than the defeat of an opposing army. I interpreted her response to Jon as cold, but that impression alone could not establish what she would do next.

Two things would change my mind. I would oppose the killing if Jon could realistically restrain her without provoking her forces, or if removing her was likely to cause greater civilian harm. I could not settle either question. Reading opposing arguments and then discussing Grey Worm's case in more depth changed my initial view. The three judges gave me distinct ways to think about it.

## Changes requested and remaining limits

I wanted clearer model guidance, a brief optional introduction to the story, and a plain explanation of reserved cost. I also wanted the application to handle a busy model more reliably. The development record reports changes to scheduling, retry delays and the interface. I have not personally verified those changes on the final deployment.

My biggest remaining concern is how much work a reader must do to verify a confident claim. I would link each argument to numbered facts in the case record and label predictions separately. A reader could then check the disputed step directly.

I have not counted refresh during execution, duplicate starts, recovery, sign-out isolation, downloads, comparison or paid reruns as personal passes in this review. The project's automated and agent-led checks are recorded separately in [verification.md](verification.md).
