// FR-02, FR-03, AC-02, AC-03: the backend runs these same cases.
import { expect, test } from "vitest";
import { configurationIssues, type Assignments, type Mode } from "./configuration";
import shared from "./configuration-cases.json";

const key = ([path, code]: string[]) => `${path} ${code}`;

test.each(shared.cases)("$name", ({ mode, assignments, issues }) => {
  const found = configurationIssues(
    mode as Mode,
    assignments as unknown as Assignments,
    shared.approved_models,
  );
  expect(found.map((issue) => key([issue.path, issue.code])).sort()).toEqual(
    issues.map(key).sort(),
  );
  expect(found.every((issue) => issue.message)).toBe(true);
});
