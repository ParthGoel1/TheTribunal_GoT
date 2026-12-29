# Interface design

The visual direction was developed on a Claude Design canvas (private to the owner), then implemented in `frontend/src`. The code is the source of truth for tokens and components.

## Idea: the chamber

A quiet stone chamber with three identical seats. It suggests a council hall through one architectural drawing and a letterform with calligraphic roots, not through parchment textures, crests or fantasy ornament.

## Rules that carry meaning

| Rule | Reason |
|---|---|
| Damson, the strongest color, marks the person's actions and judgment, plus the header. | The final judgment belongs to the person. |
| Defence and prosecution use the same layout, size and heading level. Their label colors are matched in contrast. | Neither side is favored. |
| All three judges use one panel style and equal widths, stacked equally on small screens. | No judge outranks another. |
| Verdicts share one neutral style. Never use green, red or side colors for them. | Color must not suggest a correct answer. |
| No tally, ranking or combined result appears anywhere. | Required by the specification. |
| Every status has its own icon and wording. | Color is never the only signal. |

## Foundations

- **Tokens:** `frontend/src/styles/tokens.css` holds color, type, spacing, radius and target size. Components should use tokens; only the arch drawing has its own fixed shades.
- **Type:** Alegreya for headings and Alegreya Sans for reading. Both are self-hosted under the SIL Open Font License, so pages make no third-party font request. The license texts ship with the app at `/licenses/third-party.txt` and are linked in the footer. Neither font declares a Reserved Font Name.
- **Components**, all in `frontend/src/ui`:
  - `Button`, `ButtonLink`, `Panel`, `StatusMessage` and `ChamberArches`.
  - `Drawer`: reading matter beside the page, for the case record and full profiles. It is the browser's own modal dialog, so the page behind it can't be used. It closes with **Close**, Escape or a click beside it, returns the focus, and reopens at the same place.
  - `SectionNav`: links to the parts of a long page, always within reach.
  - `Reader`: one long text at a time with tabs, or all beside each other from 64 rem. Every text is already in the page and complete, so switching asks for nothing.
- **Forms:** each field has a visible label. A problem gets a thicker border and wording beside the field, and checking the form moves focus to the first one.
- **Layout:** one column on phones, more from 40, 52 or 64 rem. Lines of running text stay within `--measure`. The case record adapts to its own width, because it also appears in the drawer. Hidden labels need a positioned container inside a drawer, or they make the dialog scroll.
- **Accessibility:** WCAG AA text contrast (tested), 44 px targets, a visible 3 px focus outline, and no animation when reduced motion is requested. **Listening with a real screen reader is still pending**, so full compliance is not claimed.
- **Theme:** light only for now.

## Pages

- **Header:** visitors see the illustrated chamber. Signed-in reviewers get a slim damson bar with three small arches and three destinations: **Case briefing**, **New trial** and **Your trials**. Healthy service is one line at the foot of the page. Only problems appear at the top.
- **Case briefing:** the question and the next step first, then the official record. **New to Game of Thrones?** is a closed section between them. It is outside the record and says that it isn’t evidence. Numbers beside the facts are only for reference. What isn't allowed as evidence has a thick ink border, not a danger color.
- **New trial:** both versions show seven arches, on one shared base or on seven separate ones. One sentence below each field describes the chosen model. The cost and the start stay together, and each amount is explained in one line. Reusing arguments is under **Advanced options**, and the summary says so when it is on.
- **Running trial:** two stages with the state of each participant, never a percentage. Finished arguments can be read. Verdicts stay hidden until all three are in, so nobody forms an opinion from a part.
- **Completed trial:** the bench comes first, three identical arched seats on one plinth. Subgrid gives each line of a seat its own row, so a long model name or a note about a second attempt can't move a verdict. The full reasoning, the arguments, **Your judgment** and the execution details follow.
- **Arguments and judgments:** claims are numbered and stronger, evidence has its own surface and the label **Supporting evidence**, and the answer to an objection is indented. A notice says that AI claims can be wrong, beside a way to the case record.
- **Your judgment:** the only damson part of a trial. Three equal answers, none selected. A failed trial has no such surface, because there is nothing to decide.
- **Your trials:** one list with rules between the entries, like a court's docket. IDs are only in the execution details.
- **Comparison:** the columns are **Earlier trial** and **Later trial**, never letters or numbers. The summary and its limits come first, then the verdicts, then the texts, one participant at a time. Texts stand beside each other from 64 rem and below each other on smaller screens. Different verdicts have an ink outline, never a color that suggests right or wrong. There is no winner, score or merged verdict.
- **Export and rerun:** the last part of an ended trial. The page says that opening it is free and a rerun isn't. The rerun drawer shows the setup and the cost first, and its button says **Start paid rerun** or **Start simulated rerun**. If a rerun isn't possible, the drawer gives the reasons and has no start button.
- **Times:** in the reader's own time zone, which is always named. Execution details also give UTC.
- **Costs:** four decimals in summaries, every digit in execution details and exports. A charge is never shown as zero.
- **Model names:** friendly names from `frontend/src/model-wording.json` in summaries, exact IDs in execution details and exports.
- **States:** waiting, generating response, waiting to retry, completed, reused, failed, not asked and unknown each have an icon and wording from `frontend/src/results/wording.ts`. A participant without a result keeps its place and says why. A trial with a reused argument is called a **Recovered trial**, never "complete". An unknown outcome is never called a failure.
- **Simulated trials and samples:** a dashed notice at the top and a dashed tag on every seat and text. **Live** has a solid tag. A simulated trial never shows an amount as its cost.
