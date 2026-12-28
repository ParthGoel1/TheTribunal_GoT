# Interface design

The visual direction was developed on a Claude Design canvas (private to the owner), then implemented in `frontend/src`. The code is the source of truth for tokens and components.

## Idea: the chamber

A quiet stone chamber with three identical seats. It suggests a council hall through one architectural drawing and a letterform with calligraphic roots, not through parchment textures, crests or fantasy ornament.

## Rules that carry meaning

| Rule | Reason |
|---|---|
| Damson, the strongest color, marks the person's actions and judgment, plus the masthead. | The final judgment belongs to the person. |
| Defence and prosecution use the same layout, size and heading level. Their label colors are matched in contrast. | Neither side is favored. |
| All three judges use one panel style and equal widths, stacked equally on small screens. | No judge outranks another. |
| Verdicts share one neutral style. Never use green, red or side colors for them. | Color must not suggest a correct answer. |
| No tally, ranking or combined result appears anywhere. | Required by the specification. |
| Every status has its own icon and wording. | Color is never the only signal. |

## Foundations

- **Tokens:** `frontend/src/styles/tokens.css` holds color, type, spacing, radius and target size. Components should use tokens; only the arch drawing has its own fixed shades.
- **Type:** Alegreya for headings and Alegreya Sans for reading. Both are self-hosted under the SIL Open Font License, so pages make no third-party font request. The license texts ship with the app at `/licenses/third-party.txt` and are linked in the footer. Neither font declares a Reserved Font Name.
- **Components:** `Panel`, `Button` (primary or outlined), `StatusMessage` and `ChamberArches` in `frontend/src/ui`. `layout.css` there holds the equal columns for the two sides and three judges.
- **Forms:** each field has a visible label. A problem gets a thicker border and wording beside the field, and checking the form moves focus to the first one. Unavailable buttons have a dashed outline and a stated reason.
- **Results:** the trial's state and the progress of all seven roles come first, then the judgments side by side, then the arguments by side. Everything is visible without expanding. Sample content has a dashed notice and a dashed **Sample** tag on every card.
- **States:** waiting, working, done, reused, failed, not asked and unknown each have an icon and wording from `frontend/src/results/wording.ts`. A role without a result keeps its card and says why. A trial with a reused argument is called a **Recovered trial**, never "complete", and the card names the source trial, date and model. An unknown outcome is never called a failure.
- **Pages:** after sign-in, the header adds **Case and setup**, **Your trials**, the reviewer's label and **Sign out**. A trial has its own address and page title, and moving between pages moves focus to the new page.
- **Simulated trials:** a dashed notice at the top and a dashed **Simulated** tag on every card, like samples. Their cost is never shown as an amount.
- **Layout:** one column on phones and two from 52 rem, with no horizontal scrolling at 320 px.
- **Accessibility:** WCAG AA text contrast (tested), 44 px targets, a visible 3 px focus outline, and no animation when reduced motion is requested.
- **Accessibility checks:** automated scans pass at 1280, 375 and 320 px, and animation stops when reduced motion is requested. Landmarks, headings and live announcements were checked in Chrome's accessibility tree. **Listening with a real screen reader is still pending**, so full compliance is not claimed.
- **Theme:** light only for now.

## Direction for later turns, not built

The canvas also sketches a damson **Your judgment** section. It will be built with its backend.
