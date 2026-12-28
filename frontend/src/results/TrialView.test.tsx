// FR-08, FR-11, NFR-05; AC-09, AC-10, AC-23: progress, retries, failures and reused arguments.
import { render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { expect, test } from "vitest";
import {
  advocateFailedTrial,
  interruptedTrial,
  judgeFailedTrial,
  recoveredTrial,
  retriedTrial,
  runningTrial,
  trialFixture,
  unknownOutcomeTrial,
} from "./fixture";
import type { Attempt, RoleResult, Trial } from "./trial";
import { TrialView } from "./TrialView";
import { attemptProblem, trialState } from "./wording";

const card = (name: string) => screen.getByRole("article", { name });
const progress = () => screen.getByRole("region", { name: "Progress by role" });
const roleProgress = (name: string) =>
  within(progress())
    .getAllByRole("listitem")
    .find((item) => item.textContent?.startsWith(name));
const verdicts = () => screen.queryAllByText(/^(NOT )?JUSTIFIED$/);

test("lists all seven roles with their progress", () => {
  render(<TrialView trial={runningTrial} />);
  expect(within(progress()).getAllByRole("listitem")).toHaveLength(7);
  expect(roleProgress("Jon Snow")).toHaveTextContent("Done");
  expect(roleProgress("Tyrion Lannister")).toHaveTextContent("Trying again, attempt 2 of 2");
  expect(roleProgress("Grey Worm")).toHaveTextContent("Working");
  expect(roleProgress("Judge A")).toHaveTextContent("Waiting");
});

test("says that judges wait for all four arguments", () => {
  render(<TrialView trial={runningTrial} />);
  expect(screen.getByRole("status")).toHaveTextContent(/judges start when all four are ready/);
  expect(verdicts()).toHaveLength(0);
  expect(card("Judge A")).toHaveTextContent("Waiting for all four arguments");
});

test("explains an error that came after the provider had started", () => {
  const attempt: Attempt = {
    number: 1,
    status: "uncertain",
    error: { category: "provider_error", issues: [] },
  };
  expect(attemptProblem(attempt)).toBe(
    "Attempt 1 has an unknown outcome. The model service reported an error after it may have started the reply. " +
      "It may still have been charged, so it wasn’t repeated.",
  );
});

// R8A-02: whether the approved model and provider are known to have answered.
const withIdentity = (identity: RoleResult["identity"], ids: string[]): Trial => ({
  ...trialFixture,
  identity: ids.length ? "unverified" : "verified",
  roles: trialFixture.roles.map((role) => ({
    ...role,
    identity: ids.includes(role.role_id) ? identity : "verified",
  })),
});

test("says which results have no confirmed source, and that the trial is no clean experiment", () => {
  render(<TrialView trial={withIdentity("unverified", ["jon_snow", "judge_b"])} />);
  expect(screen.getByText(/isn’t a verified experiment/)).toBeVisible();
  for (const name of ["Jon Snow", "Judge B"]) {
    expect(card(name)).toHaveTextContent(/isn’t confirmed which model and provider answered/i);
  }
  expect(card("Judge A")).not.toHaveTextContent(/confirmed/i);
  expect(verdicts()).toHaveLength(3);
});

test("says when a source later turned out to be a different one", () => {
  render(<TrialView trial={withIdentity("conflicting", ["jon_snow"])} />);
  expect(card("Jon Snow")).toHaveTextContent(/didn’t come from the chosen model and provider/i);
});

test.each(["simulated", "verified", null, undefined] as const)(
  "adds no doubt about sources when the identity is %s",
  (identity) => {
    const roles = trialFixture.roles.map((role) => ({ ...role, identity }));
    render(<TrialView trial={{ ...trialFixture, identity, roles }} />);
    expect(document.body).not.toHaveTextContent(/confirmed|verified/i);
  },
);

// R8A-04: an attempt that was recorded too late to be sent.
test("says that a call was never sent, and doesn’t count it as an answer that failed", () => {
  const unsent = (number: number): Attempt => ({
    number,
    status: "failed",
    error: { category: "not_sent", issues: [] },
  });
  const refused: Attempt = {
    number: 1,
    status: "failed",
    error: { category: "rate_limited", issues: [] },
  };
  const [jon, tyrion, ...rest] = trialFixture.roles;
  const none = { status: "failed", output: null } as const;
  const trial = {
    ...trialFixture,
    status: "failed",
    error_category: "deadline_passed",
    roles: [
      { ...jon, ...none, attempts: [unsent(1)] },
      { ...tyrion, ...none, attempts: [refused, unsent(2)] },
      ...rest,
    ],
  } as Trial;
  render(<TrialView trial={trial} />);
  expect(attemptProblem(unsent(1))).toBe(
    "Attempt 1 wasn’t sent, because too little time was left. It cost nothing.",
  );
  expect(roleProgress("Jon Snow")).toHaveTextContent("Not asked");
  expect(card("Jon Snow")).toHaveTextContent("The trial stopped before this participant was asked");
  expect(roleProgress("Tyrion Lannister")).toHaveTextContent(/Failed$/);
  expect(card("Tyrion Lannister")).toHaveTextContent("didn’t give a usable reply");
});

test("shows a completed trial without failure wording", () => {
  render(<TrialView trial={trialFixture} />);
  expect(screen.getByRole("status")).toHaveTextContent("Trial complete");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(document.body).not.toHaveTextContent(/attempt|reused|failed|unknown/i);
});

test("shows that a role succeeded on its second attempt, and why the first failed", () => {
  render(<TrialView trial={retriedTrial} />);
  expect(roleProgress("Tyrion Lannister")).toHaveTextContent("Done on attempt 2");
  expect(card("Tyrion Lannister")).toHaveTextContent(
    "Attempt 1 failed. The reply wasn’t in the required format (2 problems).",
  );
  expect(card("Tyrion Lannister")).toHaveTextContent("Position of tyrion_lannister");
  expect(card("Jon Snow")).not.toHaveTextContent("Attempt");
});

test("labels a recovered trial and shows where the argument came from", () => {
  render(<TrialView trial={recoveredTrial} />);
  expect(screen.getByRole("status")).toHaveTextContent(
    /Recovered trial.*1 argument.*earlier trial/,
  );
  expect(document.body).not.toHaveTextContent("Trial complete");
  expect(roleProgress("Grey Worm")).toHaveTextContent("Reused from an earlier trial");
  const reused = card("Grey Worm");
  expect(within(reused).getByText("Reused argument")).toBeVisible();
  expect(reused).toHaveTextContent("7d0c4f7e-0000-4000-8000-000000000001");
  expect(reused).toHaveTextContent("synthetic/model-4-build-7");
  expect(within(reused).getByText(/20 December 2026/)).toHaveAttribute(
    "datetime",
    "2026-12-20T10:30:00Z",
  );
  expect(reused).toHaveTextContent("Position of grey_worm");
  expect(screen.getAllByText("Reused argument")).toHaveLength(1);
});

test("keeps the other arguments when an advocate fails, and shows no verdict", () => {
  render(<TrialView trial={advocateFailedTrial} />);
  expect(screen.getByRole("alert")).toHaveTextContent(
    /Trial failed.*argument is missing.*judges weren’t asked/,
  );
  expect(roleProgress("Daenerys Targaryen")).toHaveTextContent("Failed after 2 attempts");
  expect(card("Daenerys Targaryen")).toHaveTextContent("No argument");
  expect(card("Daenerys Targaryen")).toHaveTextContent(
    "Attempt 2 failed. The model service refused the request or reported an error.",
  );
  for (const name of ["jon_snow", "tyrion_lannister", "grey_worm"]) {
    expect(screen.getByText(`Position of ${name}`)).toBeVisible();
  }
  expect(verdicts()).toHaveLength(0);
  expect(roleProgress("Judge A")).toHaveTextContent("Not asked");
});

test("shows partial judgments as an incomplete set", () => {
  render(<TrialView trial={judgeFailedTrial} />);
  expect(screen.getByRole("alert")).toHaveTextContent(/Trial failed.*not a complete set/);
  expect(verdicts()).toHaveLength(2);
  expect(card("Judge C")).toHaveTextContent("No judgment");
  expect(within(card("Judge C")).queryByText(/JUSTIFIED/)).not.toBeInTheDocument();
});

test.each([
  ["a timeout", unknownOutcomeTrial, "No reply arrived in time."],
  ["an interruption", interruptedTrial, "The app stopped during this call."],
])("explains an unknown outcome after %s", (_case, trial, reason) => {
  render(<TrialView trial={trial} />);
  expect(roleProgress("Jon Snow")).toHaveTextContent("Outcome unknown");
  expect(card("Jon Snow")).toHaveTextContent("No argument was received.");
  expect(card("Jon Snow")).toHaveTextContent(
    `Attempt 1 has an unknown outcome. ${reason} It may still have been charged, so it wasn’t repeated.`,
  );
});

test("says when the app stopped before a trial finished", () => {
  render(<TrialView trial={interruptedTrial} />);
  expect(screen.getByRole("alert")).toHaveTextContent(/Trial failed.*app stopped/);
});

test.each<[string, Trial]>([
  ["completed", trialFixture],
  ["running", runningTrial],
  ["recovered", recoveredTrial],
  ["advocate failed", advocateFailedTrial],
  ["judge failed", judgeFailedTrial],
  ["unknown outcome", unknownOutcomeTrial],
])("has seven cards and no accessibility violations when %s", async (_state, trial) => {
  const { container } = render(
    <main>
      <h1>Page</h1>
      <h2>Trial</h2>
      <TrialView trial={trial} />
    </main>,
  );
  expect(screen.getAllByRole("article")).toHaveLength(7);
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations.map((violation) => violation.id)).toEqual([]);
});

// FR-08; AC-18: every kind of failure is told apart.
test.each([
  ["invalid_json", /wasn’t readable/],
  ["truncated", /reached its length limit/],
  ["rate_limited", /too many requests/],
  ["provider_unavailable", /wasn’t available/],
  ["authentication_failed", /didn’t accept this app’s access/],
  ["insufficient_credits", /no credit left/],
  ["request_rejected", /didn’t accept the request/],
  ["content_refused", /declined to answer/],
  ["wrong_model", /different model/],
  ["wrong_provider", /different provider/],
  ["model_error", /reported an error/],
])("explains the failure %s", (category, reason) => {
  const attempt: Attempt = { number: 1, status: "failed", error: { category, issues: [] } };
  expect(attemptProblem(attempt)).toMatch(reason);
});

test.each([
  ["deadline_passed", /took too long/],
  ["budget_refused", /budget/],
  ["storage_failed", /couldn’t be saved/],
])("explains a trial that ended with %s", (error_category, reason) => {
  const trial = { ...judgeFailedTrial, error_category };
  expect(trialState(trial).text).toMatch(reason);
});
