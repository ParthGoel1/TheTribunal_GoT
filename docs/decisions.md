# Decision log

Decisions are recorded in our own words. All entries below were approved by Parth Goel (owner) on 24 December 2026, in response to the plan and recommendations from the initial planning run. Customer decisions D-01 to D-07 are in [spec.md](../spec.md).

| ID | Choice | Alternatives considered | Reason | Affects |
|---|---|---|---|---|
| DEC-01 | Build in eight bounded turns, each separately approved. | Larger slices with fewer reviews | Small turns keep work reviewable and evidence specific. | All |
| DEC-02 | Keep the course pack and extracted text out of Git until redistribution permission is confirmed. Identify assets by SHA-256; use synthetic test fixtures where appropriate. | Commit the pack; paraphrase the profiles | Git history is hard to retract, and paraphrasing would break the verbatim requirement. | FR-01, FR-18, NFR-08, AC-01 |
| DEC-03 | The agent may make meaningful local commits within an authorized turn. No pushing, no amending published history, no starting the next turn without approval. | Owner makes every commit after review | Allows separate test and implementation commits while keeping owner control. Replaces the earlier rule that only the owner commits. | NFR-08, AC-21 |
| DEC-04 | Persistence comes before paid inference, and minimal frontend work accompanies each backend component. | Original roadmap with live inference first; frontend after turn 8 | Attempts must be saved before dispatch, so live calls need the database. Incremental frontend work exposes integration problems early. | FR-04, FR-10, FR-11, AC-24 |
| DEC-05 | Individual access codes tied to persistent reviewer identities, stored securely, with authenticated sessions. | One shared code; ownership by session cookie | Session ownership would lose history on expiry, and a shared code would mix reviewers' private records. | FR-19, NFR-02, NFR-07, AC-17, AC-26 |
| DEC-06 | Owner-only publication flag for completed trials, excluding human judgments and sensitive information. | Publish everything; no public demo | The specification promised public demos without a mechanism. Adds FR-20. | FR-20, NFR-07, AC-25 |
| DEC-07 | Separate OpenRouter keys: $1 development, $3 hosted, $1 reserved. Keep actual, estimated and reserved cost distinct; treat unknown cost conservatively. | One shared key and ledger | Separate local and hosted databases cannot each see all spending on one key. | FR-10, NFR-03, AC-11, AC-27 |
| DEC-08 | One single-origin container for React and FastAPI, with managed PostgreSQL. Provider still open pending research into current options and prices. | Separately hosted frontend and backend | Fewer moving parts, simpler cookies and CORS. | FR-17, NFR-02, AC-20 |
| DEC-09 | Keep official profiles verbatim. The shared prompt requires charge-sheet grounding for advocate arguments and bars later events from informing the judgment. | Edit profiles; rely on profiles alone | The pack admits television events generally but asks for charge-sheet support, and one profile mentions a later event. Assessed semantically. | FR-05, FR-06, section 12 |
| DEC-10 | Seven distinct affordable models that support the required structured outputs. No silent substitution. Live inference needs explicit approval. | Models without structured-output support; automatic fallback | Comparable output handling and honest attribution. Specific models remain open. | FR-02, FR-03, AC-03 |
| DEC-11 | TDD where appropriate, offline regression and database integration tests, frontend verification, and eventually GitHub Actions CI, with evidence linked to requirement IDs. | Manual checks only | Repeatable evidence without spending inference credit. | NFR-08, AC-21 |
| DEC-12 | The public repository is https://github.com/ParthGoel1/TheTribunal_GoT. Public documents refer to the course instructor/customer by role only. Commits use a repository-local GitHub noreply address. | Keep naming the instructor | Avoids publishing personal details unnecessarily. The already published baseline `01315d4` still contains the name; published history is not rewritten. Approved with Turn 1. | NFR-07, NFR-08 |
| DEC-13 | Use Claude Design to set the visual direction: a restrained stone chamber, damson reserved for the person's actions and judgment, matched colors for the two sides, and one neutral style for every verdict. See [design.md](design.md). | Parchment and heraldic styling; a plain dashboard; red and green verdicts | Meets the courtroom brief without ornament and keeps arguments and judgments visually equal. Direction approved by the owner on 24 December 2026. | NFR-05, FR-11, FR-15 |
| DEC-14 | Self-host Alegreya and Alegreya Sans, and use plain CSS tokens with a few small components. | Google-hosted fonts; a CSS framework or component library | No third-party requests from visitors and fewer dependencies. | NFR-06, NFR-07 |
| DEC-15 | Store the case as private JSON files, one per asset, and commit only a manifest of SHA-256 hashes. Verify every file on each request and refuse the whole case if any file is missing or altered. | Read the `.docx` at runtime; load once at startup; show the parts that verify | Keeps restricted text out of Git and the image, and never presents a partial or altered case as official. | FR-01, NFR-02, AC-01 |
| DEC-16 | A snapshot is canonical JSON of the whole case, addressed by its SHA-256. Templates, schemas and settings join it with the prompts in Turn 4. | Hash each file only; a sequential version number | Identical content always has the same identity, and a changed snapshot is detectable. | FR-18, AC-22 |
| DEC-17 | A word is a piece of text between whitespace, en dashes or em dashes that contains a letter or digit. Hyphenated words and contractions count once. See [contracts.md](contracts.md). | Split on whitespace only; a language-aware tokenizer | Predictable, and dashes can't be used to exceed the closing limit. Agent's choice in Turn 3, for owner review. | FR-07, AC-08 |
| DEC-18 | Reject any response with extra or repeated fields, converted types or text around the JSON. Report all problems together, without repeating the response's words. "One sentence" for a position is left to human review. | Repair or ignore small faults; quote the faulty text | Never alters model output silently, and keeps hidden instructions out of retry feedback. Strictness may cause more paid retries. Agent's choice in Turn 3, for owner review. | FR-07, NFR-07, AC-08 |
| DEC-19 | Models come from a versioned list and must match it exactly. Development entries start with `synthetic/`, and a list may not mix synthetic and real models. | Resolve aliases; allow free text | Prevents hidden substitution and mislabeled models. Agent's choice in Turn 3; real models need approval in Turn 8. | FR-02, FR-03, AC-03 |

## External references

The owner reviewed two external repositories for engineering inspiration:

- https://github.com/Shlomi-Hazan/ase26-the-tribunal
- https://github.com/guycn1/tribunal

Lessons noted by the owner: atomic run claims, budget preflight, per-attempt cost accounting, background execution, bounded retries and genuine audit trails. Their implementation is not to be copied, and requirements that conflict with our specification are not adopted. The agent has not opened either repository as of this entry.

## Still open

Exact revised deadline; hosting provider; seven-model allowlist, pricing and settings; asset redistribution permission, including public display of the case text in the app.
