# Model output contracts

Implemented in `backend/app/contracts.py` (FR-07, AC-08). Validation is strict: no extra, missing or repeated fields, no type conversion, and nothing around the JSON.

**Passing validation shows only that a response has the right shape.** It does not show that the response is true, fair, grounded in the case or philosophically sound. A person assesses those points using section 12 of the [specification](../spec.md).

## What is checked, and how

| Requirement | Automatic structural check | Human semantic check |
|---|---|---|
| Position | Present and contains text | Is one sentence; matches the assigned side; says why |
| Three arguments | Exactly three, each with a point and evidence | Evidence can be found in the charge sheet |
| Counterargument | Statement and response present | Stated fairly and actually answered |
| Closing | Present, 120 words or fewer | Argues the side without claiming the verdict |
| Verdict | Exactly `JUSTIFIED` or `NOT JUSTIFIED` | Follows from the reasoning |
| Main principle | Present | Belongs to the assigned judge's profile |
| Reasons | At least two, each with a reason and evidence | Based on permitted facts |
| Strongest objection | Statement and response present | Is the strongest one, and is answered |
| Doubt | Present | Could plausibly change the outcome |

"One sentence" is left to people because automatic sentence counting misreads abbreviations and quotations, and a false rejection would cost a paid retry.

## Word count

A word is a piece of text between whitespace, en dashes (–) or em dashes (—) that contains at least one letter or digit.

- `oath-breaking` and `wasn't` each count as one word.
- `fire—and—blood` counts as three.
- Punctuation on its own is not counted.

The same rule decides whether a field contains text, so `...` counts as blank.

## Cut-off responses

A response whose `finish_reason` is `length` is refused as `truncated`, even if it parses and meets the contract: the provider says that the model had more to write. This holds for advocates, judges and replies that are checked after a restart. The text, usage and cost are kept, and the call isn't repeated with the same limit. A result that was accepted before this rule stays on record, but it is neither reused nor compared.

## Errors

Each problem has a `path` (such as `arguments[1].evidence`), a stable `code` and a `message`. All problems found are reported together. A response that isn't valid JSON, or repeats a field, gets that single error because its content can't be read reliably.

Codes: `missing`, `blank`, `wrong_type`, `wrong_count`, `too_long`, `invalid_choice`, `unexpected_field`, `repeated_field`, `invalid_character` (a null character), `invalid_json`.

Messages never repeat the response's own words, including field names it invented. They can therefore be sent back as retry feedback without passing on instructions hidden in the output. The rejected reply itself is saved exactly as it arrived (see [database.md](database.md)).
