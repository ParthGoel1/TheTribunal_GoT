// FR-08, FR-11, NFR-05; AC-09, AC-10, AC-23: progress, retries, failures and reused arguments.
import { fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { expect, test } from "vitest";
import {
  advocateFailedTrial,
  busyTrial,
  interruptedTrial,
  judgeFailedTrial,
  recoveredTrial,
  retriedTrial,
  runningTrial,
  takingTurnsTrial,
  trialFixture,
  unknownOutcomeTrial,
} from "./fixture";
import type { Attempt, RoleResult, Trial } from "./trial";
import { TrialStatus, TrialView } from "./TrialView";
import { attemptProblem, trialState } from "./wording";

const card = (name: string) => screen.getByRole("article", { name, hidden: true });
const seat = (name: string) => screen.getByRole("region", { name });
const show = (trial: Trial) =>
  render(
    <>
      <TrialStatus trial={trial} />
      <TrialView trial={trial} />
    </>,
  );
/** Progress is a list while the trial runs, and a row of the details afterwards. */
const roleProgress = (name: string) =>
  screen.queryByRole("row", { name: new RegExp(`^${name}`), hidden: true }) ??
  screen.getAllByRole("listitem").find((item) => item.textContent?.startsWith(name));
const verdicts = () =>
  screen
    .queryAllByRole("region", { name: /^Judge [ABC]$/ })
    .flatMap((judge) => within(judge).queryAllByText(/^(NOT )?JUSTIFIED$/));

test("lists all seven roles with their progress", () => {
  show(runningTrial);
  const lists = ["The advocates argue", "The judges decide"].map((name) =>
    within(screen.getByRole("list", { name })).getAllByRole("listitem"),
  );
  expect(lists.map((items) => items.length)).toEqual([4, 3]);
  expect(roleProgress("Jon Snow")).toHaveTextContent("Completed");
  expect(roleProgress("Tyrion Lannister")).toHaveTextContent("Generating response, attempt 2 of 2");
  expect(roleProgress("Grey Worm")).toHaveTextContent("Generating response");
  expect(roleProgress("Judge A")).toHaveTextContent("Waiting");
});

test("says that judges wait for all four arguments", () => {
  show(runningTrial);
  expect(screen.getByRole("status")).toHaveTextContent(/judges start when all four are ready/);
  expect(verdicts()).toHaveLength(0);
  expect(screen.getByText(/when all four arguments have been checked and saved/)).toBeVisible();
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
  show(withIdentity("unverified", ["jon_snow", "judge_b"]));
  expect(screen.getByText(/isn’t a verified experiment/)).toBeVisible();
  for (const name of ["Jon Snow", "Judge B"]) {
    expect(card(name)).toHaveTextContent(/isn’t confirmed which model and provider answered/i);
  }
  expect(card("Judge A")).not.toHaveTextContent(/confirmed/i);
  expect(verdicts()).toHaveLength(3);
});

test("says when a source later turned out to be a different one", () => {
  show(withIdentity("conflicting", ["jon_snow"]));
  expect(card("Jon Snow")).toHaveTextContent(/didn’t come from the chosen model and provider/i);
});

test.each(["simulated", "verified", null, undefined] as const)(
  "adds no doubt about sources when the identity is %s",
  (identity) => {
    const roles = trialFixture.roles.map((role) => ({ ...role, identity }));
    show({ ...trialFixture, identity, roles });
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
  show(trial);
  expect(attemptProblem(unsent(1))).toBe(
    "Attempt 1 wasn’t sent, because too little time was left. It cost nothing.",
  );
  expect(roleProgress("Jon Snow")).toHaveTextContent("Not asked");
  expect(card("Jon Snow")).toHaveTextContent("The trial stopped before this participant was asked");
  expect(roleProgress("Tyrion Lannister")).toHaveTextContent("Failed");
  expect(roleProgress("Tyrion Lannister")).not.toHaveTextContent("Failed after");
  expect(card("Tyrion Lannister")).toHaveTextContent("didn’t give a usable reply");
});

test("shows a completed trial without failure wording", () => {
  show(trialFixture);
  expect(screen.getByRole("status")).toHaveTextContent("Trial complete");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(document.body).not.toHaveTextContent(/attempt \d|reused|failed|unknown/i);
});

test("shows that a role succeeded on its second attempt, and why the first failed", () => {
  show(retriedTrial);
  expect(roleProgress("Tyrion Lannister")).toHaveTextContent("Completed on attempt 2");
  expect(card("Tyrion Lannister")).toHaveTextContent(
    "Attempt 1 failed. The reply wasn’t in the required format (2 problems).",
  );
  expect(card("Tyrion Lannister")).toHaveTextContent("Position of tyrion_lannister");
  expect(card("Jon Snow")).not.toHaveTextContent("Attempt");
});

test("labels a recovered trial and shows where the argument came from", () => {
  show(recoveredTrial);
  expect(screen.getByRole("status")).toHaveTextContent(
    /Recovered trial.*1 argument.*earlier trial/,
  );
  expect(document.body).not.toHaveTextContent("Trial complete");
  expect(roleProgress("Grey Worm")).toHaveTextContent("Reused from an earlier trial");
  const reused = card("Grey Worm");
  expect(within(reused).getByText("Reused argument")).toBeInTheDocument();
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
  show(advocateFailedTrial);
  expect(screen.getByRole("alert")).toHaveTextContent(
    /Trial failed.*no usable reply from one advocate.*judges weren’t asked/,
  );
  expect(roleProgress("Daenerys Targaryen")).toHaveTextContent("Failed after 2 attempts");
  expect(card("Daenerys Targaryen")).toHaveTextContent("No argument");
  expect(card("Daenerys Targaryen")).toHaveTextContent(
    "Attempt 2 failed. The model service refused the request or reported an error.",
  );
  for (const name of ["jon_snow", "tyrion_lannister", "grey_worm"]) {
    expect(screen.getByText(`Position of ${name}`)).toBeInTheDocument();
  }
  expect(verdicts()).toHaveLength(0);
  expect(roleProgress("Judge A")).toHaveTextContent("Not asked");
});

test("shows partial judgments as an incomplete set", () => {
  show(judgeFailedTrial);
  expect(screen.getByRole("alert")).toHaveTextContent(/Trial failed.*not a complete set/);
  expect(verdicts()).toHaveLength(2);
  expect(card("Judge C")).toHaveTextContent("No judgment");
  expect(within(card("Judge C")).queryByText(/JUSTIFIED/)).not.toBeInTheDocument();
  expect(seat("Judge C")).toHaveTextContent("Failed after 2 attempts");
  expect(screen.getByText(/no complete set of verdicts/)).toBeVisible();
});

test.each([
  ["a timeout", unknownOutcomeTrial, "No reply arrived in time."],
  ["an interruption", interruptedTrial, "The app stopped during this call."],
])("explains an unknown outcome after %s", (_case, trial, reason) => {
  show(trial);
  expect(roleProgress("Jon Snow")).toHaveTextContent("Outcome unknown");
  expect(card("Jon Snow")).toHaveTextContent("No argument was received.");
  expect(card("Jon Snow")).toHaveTextContent(
    `Attempt 1 has an unknown outcome. ${reason} It may still have been charged, so it wasn’t repeated.`,
  );
});

test("says when the app stopped before a trial finished", () => {
  show(interruptedTrial);
  expect(screen.getByRole("alert")).toHaveTextContent(/Trial failed.*app stopped/);
});

test.each<[string, Trial, number]>([
  ["completed", trialFixture, 7],
  ["running", runningTrial, 2],
  ["recovered", recoveredTrial, 7],
  ["taking turns", takingTurnsTrial, 0],
  ["advocate failed", advocateFailedTrial, 7],
  ["a model was busy", busyTrial, 7],
  ["judge failed", judgeFailedTrial, 7],
  ["unknown outcome", unknownOutcomeTrial, 7],
])("shows every text and has no accessibility violations when %s", async (_state, trial, texts) => {
  const { container } = render(
    <main>
      <h1>Page</h1>
      <h2>Trial</h2>
      <TrialStatus trial={trial} />
      <TrialView trial={trial} />
    </main>,
  );
  expect(screen.queryAllByRole("article", { hidden: true })).toHaveLength(texts);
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

// Reading (Turn 9): one text at a time, or all of them beside each other.
const tab = (name: RegExp) => screen.getByRole("tab", { name });

test("shows three equal verdicts first, each with a way to its complete reasoning", () => {
  show(trialFixture);
  for (const [name, framework, basis] of [
    ["Judge A", "Duty and Right", "Profile based on Kant"],
    ["Judge B", "Harm and Liberty", "Profile based on Mill"],
    ["Judge C", "Power and Responsibility", "Profile based on Arendt"],
  ] as const) {
    expect(seat(name)).toHaveTextContent(framework);
    expect(seat(name)).toHaveTextContent(basis);
    expect(seat(name).className).toBe(seat("Judge A").className);
  }
  expect(card("Judge C")).not.toBeVisible();
  fireEvent.click(within(seat("Judge C")).getByRole("button", { name: /Read Judge C/ }));
  expect(card("Judge C")).toBeVisible();
  expect(card("Judge A")).not.toBeVisible();
  expect(verdicts()).toHaveLength(3);
});

test("says beside a verdict that it took a second attempt", () => {
  const roles = trialFixture.roles.map((role) =>
    role.role_id === "judge_a"
      ? { ...role, attempts: retriedTrial.roles.find(({ attempts }) => attempts.length > 1)!.attempts }
      : role,
  );
  show({ ...trialFixture, roles });
  expect(seat("Judge A")).toHaveTextContent("Answered on attempt 2");
  expect(seat("Judge B")).not.toHaveTextContent("attempt");
});

test("moves between the advocates with the arrow keys", () => {
  show(trialFixture);
  const list = screen.getByRole("tablist", { name: "Advocates" });
  tab(/Jon Snow/).focus();
  fireEvent.keyDown(list, { key: "ArrowRight" });
  expect(tab(/Tyrion Lannister/)).toHaveFocus();
  expect(tab(/Tyrion Lannister/)).toHaveAttribute("aria-selected", "true");
  expect(card("Tyrion Lannister")).toBeVisible();
  expect(card("Jon Snow")).not.toBeVisible();
  fireEvent.keyDown(list, { key: "End" });
  expect(tab(/Grey Worm/)).toHaveFocus();
  fireEvent.keyDown(list, { key: "ArrowRight" });
  expect(tab(/Jon Snow/)).toHaveFocus();
  expect(within(list).getAllByRole("tab").filter((each) => each.tabIndex === 0)).toHaveLength(1);
});

test("shows all three judgments together and returns to one", () => {
  show(trialFixture);
  fireEvent.click(screen.getByRole("button", { name: "All three together" }));
  for (const name of ["Judge A", "Judge B", "Judge C"]) expect(card(name)).toBeVisible();
  expect(screen.queryByRole("tablist", { name: "Complete reasoning" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "One judge at a time" }));
  expect(card("Judge A")).toBeVisible();
  expect(card("Judge B")).not.toBeVisible();
});

test("tells claims, evidence, objection and answer apart", () => {
  show(trialFixture);
  expect(within(card("Jon Snow")).getAllByText("Supporting evidence")).toHaveLength(3);
  for (const label of ["Position", "Strongest opposing point", "Closing statement"]) {
    expect(within(card("Jon Snow")).getByText(label)).toBeVisible();
  }
  for (const label of ["Main principle", "Strongest objection", "Answer to the objection"]) {
    expect(within(card("Judge A")).getByText(label)).toBeVisible();
  }
  expect(screen.getByText(/AI wrote these arguments. Their claims can be wrong/)).toBeVisible();
});

test("keeps back the verdicts of a running trial until all three are in", () => {
  const roles = trialFixture.roles.map((role) =>
    role.role_id === "judge_c" ? { ...role, status: "running", output: null } : role,
  ) as Trial["roles"];
  show({ ...trialFixture, status: "running_judges", roles });
  expect(document.body).not.toHaveTextContent(/JUSTIFIED/);
  expect(roleProgress("Judge A")).toHaveTextContent("Completed");
  expect(roleProgress("Judge C")).toHaveTextContent("Generating response");
  expect(card("Jon Snow")).toHaveTextContent("Position of jon_snow");
});

test("opens the execution details by itself only when a trial failed", () => {
  const details = () => screen.getByText(/^Models, attempts, time/).closest("details");
  const { unmount } = show(trialFixture);
  expect(details()).not.toHaveAttribute("open");
  unmount();
  show(judgeFailedTrial);
  expect(details()).toHaveAttribute("open");
  expect(details()).toHaveTextContent("Judge C: Attempt 1 failed.");
});

// The owner's testing on 29 December 2026: a busy model, turns, and what to do about it.
const icon = (name: string) => roleProgress(name)!.querySelector("svg")!.outerHTML;

test("tells apart who is working, who waits for a turn and who waits to try again", () => {
  show(takingTurnsTrial);
  expect(roleProgress("Tyrion Lannister")).toHaveTextContent("Generating response");
  expect(roleProgress("Daenerys Targaryen")).toHaveTextContent("Waiting for its turn");
  expect(roleProgress("Jon Snow")).toHaveTextContent("Waiting to retry. The service was busy");
  expect(roleProgress("Judge A")).toHaveTextContent("Waiting for the arguments");
  expect(document.body).not.toHaveTextContent(/failed/i);
  expect(icon("Jon Snow")).toBe(icon("Grey Worm"));
  expect(icon("Tyrion Lannister")).not.toBe(icon("Grey Worm"));
  expect(screen.getByText(/models take one question at a time/)).toBeVisible();
});

test("mentions turns only while somebody waits for one", () => {
  show(runningTrial);
  expect(document.body).not.toHaveTextContent(/one question at a time/);
});

test("a waiting judge isn’t said to wait for arguments that are ready", () => {
  const roles = trialFixture.roles.map((role) =>
    role.role_id === "judge_c" ? { ...role, status: "pending", attempts: [], output: null } : role,
  ) as RoleResult[];
  show({ ...trialFixture, status: "running_judges", roles });
  expect(roleProgress("Judge C")).toHaveTextContent("Waiting for its turn");
});

test("a failure that is never repeated isn’t called waiting", () => {
  const roles = takingTurnsTrial.roles.map((role) =>
    role.role_id === "jon_snow"
      ? {
          ...role,
          attempts: [
            { number: 1, status: "failed", error: { category: "content_refused", issues: [] } },
          ],
        }
      : role,
  ) as RoleResult[];
  show({ ...takingTurnsTrial, roles });
  expect(roleProgress("Jon Snow")).toHaveTextContent("Failed");
  expect(roleProgress("Jon Snow")).not.toHaveTextContent("Waiting");
});

test("says why a busy model ended the trial, what is missing and what to do", () => {
  show(busyTrial);
  const alert = screen.getByRole("alert");
  expect(alert).toHaveTextContent(
    "Trial failed. The model service was too busy, so three advocates couldn’t answer. " +
      "The judges weren’t asked. The other results are kept below. " +
      "This is usually temporary. Wait a few minutes and start a new trial, or choose another model.",
  );
  expect(document.body).not.toHaveTextContent(/429|rate.limit|retry-after/i);
});

const endedBy = (category: string, reason?: Attempt["rate_limit_reason"]): Trial => ({
  ...busyTrial,
  roles: busyTrial.roles.map((role) => ({
    ...role,
    attempts: role.attempts.map((attempt) =>
      attempt.error
        ? { ...attempt, rate_limit_reason: reason, error: { category, issues: [] } }
        : attempt,
    ),
  })),
});

test.each<[string, Attempt["rate_limit_reason"], RegExp, RegExp]>([
  ["rate_limited", "account", /reached a limit of this app’s account/, /runs this app/],
  ["rate_limited", "new_account", /reached a limit of this app’s account/, /runs this app/],
  ["rate_limited", "held_credit", /too busy/, /Wait a few minutes/],
  ["rate_limited", null, /too busy/, /Wait a few minutes/],
  ["provider_unavailable", undefined, /wasn’t available/, /Wait a few minutes/],
  ["authentication_failed", undefined, /didn’t accept this app’s access/, /runs this app/],
  ["insufficient_credits", undefined, /no credit left/, /runs this app/],
  ["invalid_output", undefined, /couldn’t be used/, /start a new trial/i],
])("gives a next step that fits the problem %s (%s)", (category, limit, cause, next) => {
  const { text } = trialState(endedBy(category, limit));
  expect(text).toMatch(cause);
  expect(text).toMatch(next);
});

test("doesn’t blame one cause if there were several", () => {
  const trial = endedBy("rate_limited", "provider");
  trial.roles[0]!.attempts[1]!.error = { category: "invalid_output", issues: [] };
  expect(trialState(trial).text).not.toMatch(/too busy/);
  expect(trialState(trial).text).toMatch(/three advocates.*start a new trial/i);
});

test("says that a call with an unknown outcome may have been charged before suggesting another", () => {
  expect(trialState(unknownOutcomeTrial).text).toMatch(/may still have been charged/);
});

test.each(["deadline_passed", "budget_refused", "storage_failed", "interrupted", "case_changed"])(
  "says what to do after %s",
  (error_category) => {
    expect(trialState({ ...busyTrial, error_category }).text).toMatch(/new trial|runs this app/);
  },
);

test("uses friendly model names in the results and exact IDs in the execution details", () => {
  const roles = trialFixture.roles.map((role) => ({ ...role, model: "openai/gpt-oss-120b" }));
  render(<TrialView trial={{ ...trialFixture, roles }} />);
  expect(seat("Judge A")).toHaveTextContent("GPT-OSS 120B");
  expect(seat("Judge A")).not.toHaveTextContent("openai/");
  const details = screen.getByRole("region", { name: "Execution details" });
  expect(details).toHaveTextContent("openai/gpt-oss-120b");
});
