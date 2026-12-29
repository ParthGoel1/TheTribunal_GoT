// FR-08, FR-11, FR-12, NFR-05; AC-05, AC-10, AC-12, AC-18: watching and replaying a stored trial.
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  interruptedTrial,
  recoveredTrial,
  runningTrial,
  trialFixture,
  unknownOutcomeTrial,
} from "../results/fixture";
import { caseFixture } from "../case/fixture";
import { SessionEnd } from "../session/session";
import { storedTrial, trialId } from "./fixture";
import { TrialPage } from "./TrialPage";
import type { StoredTrial } from "./trials";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const foreseen = { estimated_usd: "0.02", maximum_usd: "0.15" };
const running: StoredTrial = {
  ...storedTrial,
  ...runningTrial,
  finished_at: null,
  duration_ms: 3000,
};

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

async function open(...replies: Array<() => Promise<Response>>) {
  const last = replies.at(-1)!;
  const queue = [...replies];
  const fetchMock = vi.fn<typeof fetch>(async () => (queue.shift() ?? last)());
  vi.stubGlobal("fetch", fetchMock);
  const onEnd = vi.fn();
  const view = render(
    <SessionEnd value={onEnd}>
      <TrialPage id={trialId} />
    </SessionEnd>,
  );
  await pass(0);
  return { ...view, fetchMock, onEnd };
}

const facts = () => screen.getByRole("region", { name: "About this trial" });
const details = () =>
  screen.getByRole("heading", { name: "Execution details" }).closest<HTMLElement>("section")!;
const card = (name: string) => screen.getByRole("article", { name, hidden: true });
const verdicts = () =>
  screen
    .getAllByRole("region", { name: /^Judge [ABC]$/ })
    .map((judge) => within(judge).getByText(/JUSTIFIED/).textContent);

test("replays a stored trial with one request and no polling", async () => {
  const { fetchMock } = await open(async () => json(storedTrial));
  expect(screen.getByText(/^Trial complete/)).toBeVisible();
  expect(verdicts()).toEqual(["JUSTIFIED", "NOT JUSTIFIED", "JUSTIFIED"]);
  await pass(60_000);
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([`/api/trials/${trialId}`]);
});

test("labels a simulated trial on the page and on every card", async () => {
  await open(async () => json(storedTrial));
  const title = screen.getByRole("heading", { level: 2, name: "The Case of the Borrowed Kettle" });
  expect(title.parentElement).toHaveTextContent("Simulated");
  expect(document.title).toBe("The Case of the Borrowed Kettle – Tribunal");
  expect(screen.getByText(/fake model wrote/)).toHaveTextContent(/No AI was used/);
  const cards = screen.getAllByRole("article", { hidden: true });
  expect(cards).toHaveLength(7);
  for (const card of cards) expect(within(card).getByText("Simulated")).toBeInTheDocument();
});

test("offers downloads and a rerun only once the trial has ended", async () => {
  const ended = await open(async () => json(storedTrial));
  expect(screen.getByRole("button", { name: "Rerun trial" })).toBeVisible();
  expect(screen.getByRole("link", { name: "Export and rerun" })).toBeVisible();
  ended.unmount();
  await open(async () => json(running));
  expect(screen.queryByRole("button", { name: "Rerun trial" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^Download/ })).not.toBeInTheDocument();
});

test("says that a trial is a rerun right after its start", async () => {
  window.history.replaceState({ rerun: true }, "");
  await open(async () => json(running));
  expect(screen.getByText(/new trial with the same setup/)).toBeVisible();
  window.history.replaceState(null, "");
});

test("does not call a real trial simulated", async () => {
  const cost = { ...foreseen, known_usd: "0.03000000", complete: true };
  await open(async () => json({ ...storedTrial, simulated: false, cost }));
  expect(screen.getByRole("heading", { level: 2 }).parentElement).toHaveTextContent("Live");
  expect(document.body).not.toHaveTextContent(/simulated|fake/i);
  expect(facts()).toHaveTextContent("Actual cost$0.03");
});

test("shows time, models, cost and version details", async () => {
  await open(async () => json(storedTrial));
  expect(screen.getByText("Version 2: Multi-model Tribunal")).toBeVisible();
  expect(facts()).toHaveTextContent("Participants with a result7 of 7");
  expect(facts()).toHaveTextContent("28 December 2026 at 16:00 GMT+5:30");
  expect(details()).toHaveTextContent("28 December 2026 at 10:30:00 UTC");
  expect(facts()).toHaveTextContent("12.3 seconds");
  expect(facts()).toHaveTextContent("Nothing was spent");
  expect(facts()).not.toHaveTextContent("$");
  expect(details()).toHaveTextContent(storedTrial.snapshot_hash);
  expect(details()).toHaveTextContent(trialId);
  const jon = card("Jon Snow");
  expect(jon).toHaveTextContent("synthetic/model-1");
  expect(jon).toHaveTextContent("2.1 seconds");
});

// FR-10; AC-11, AC-27: what was asked, answered and charged.
const call = {
  number: 1,
  status: "succeeded",
  error: null,
  requested_settings: {
    max_output_tokens: 2000,
    temperature: 0.7,
    timeout_seconds: 90,
    reasoning: { effort: "low" },
    provider: "test-provider",
  },
  returned_model: "test/model",
  provider_name: "Test Provider",
  provider_request_id: "gen-1",
  finish_reason: "stop",
  latency_ms: 2100,
  input_tokens: 1200,
  output_tokens: 300,
  reasoning_tokens: 120,
  cost: { usd: "0.00200000", status: "reported", estimated_usd: "0.0021", maximum_usd: "0.0052" },
} as const;

async function openCall(changes: object) {
  const [first, ...rest] = storedTrial.roles;
  const roles = [{ ...first, attempts: [{ ...call, ...changes }] }, ...rest];
  const cost = {
    known_usd: "0.002",
    complete: false,
    estimated_usd: "0.0214",
    maximum_usd: "0.1567",
  };
  await open(async () => json({ ...storedTrial, simulated: false, cost, roles }));
  return screen.getByText("Call details of Jon Snow").closest("details")!;
}

test("shows what a paid call used, and what it cost", async () => {
  const call = await openCall({});
  expect(call).toHaveTextContent("ProviderTest Provider");
  expect(call).toHaveTextContent("1,200 read, 300 written (120 of them for reasoning)");
  expect(call).toHaveTextContent("Actual cost$0.002, as the provider reported it");
  expect(call).toHaveTextContent("Estimated before the call$0.0021, with $0.0052 reserved");
  expect(call).toHaveTextContent("gen-1");
  const row = screen.getByRole("row", { name: /^Jon Snow/, hidden: true });
  expect(row).toHaveTextContent("Test Provider");
  expect(row).toHaveTextContent("1,200 read, 300 written$0.002");
  expect(details()).toHaveTextContent("Estimated before the start$0.0214, with $0.1567 reserved");
});

test("an unknown cost is neither zero nor an estimate", async () => {
  const cost = { ...call.cost, usd: null, status: "unknown" };
  const changes = { cost, provider_name: null, input_tokens: null, output_tokens: null };
  const call_ = await openCall({ ...changes, reasoning_tokens: null, finish_reason: null });
  expect(screen.getByRole("row", { name: /^Jon Snow/, hidden: true })).toHaveTextContent(/Unknown$/);
  expect(facts()).toHaveTextContent("Some charges have not yet been confirmed: 1 call.");
  expect(call_).toHaveTextContent(
    "Actual costUnknown. The $0.0052 reserved for it counts until it is known",
  );
  expect(call_).toHaveTextContent("ProviderUnknown");
  expect(call_).toHaveTextContent("TokensUnknown");
});

test("a call that was never sent cost nothing, and nobody had to report that", async () => {
  const unsent = await openCall({ cost: { ...call.cost, usd: "0.00000000", status: "not_sent" } });
  expect(unsent).toHaveTextContent("Actual costNothing, because it was never sent");
});

test("a corrected cost says so", async () => {
  const corrected = await openCall({ cost: { ...call.cost, usd: "0.005", status: "corrected" } });
  expect(corrected).toHaveTextContent("Actual cost$0.005, corrected later");
});

test("a simulated trial shows no call costs", async () => {
  await open(async () => json(storedTrial));
  expect(screen.getByText(/A fake model wrote/)).toBeVisible();
  expect(screen.queryByText(/^Call details/)).toBeNull();
  expect(facts()).not.toHaveTextContent(/estimated/i);
});

test("says when part of a real cost is unknown", async () => {
  const cost = { ...foreseen, known_usd: "0.01230000", complete: false };
  await open(async () => json({ ...storedTrial, simulated: false, cost }));
  expect(facts()).toHaveTextContent("At least $0.0123");
  expect(facts()).toHaveTextContent("Some charges have not yet been confirmed.");
});

test("follows a running trial until it ends, then stops asking", async () => {
  const { fetchMock } = await open(
    async () => json(running),
    async () => json({ ...running, duration_ms: 5000 }),
    async () => json(storedTrial),
  );
  expect(screen.getByText(/advocates are preparing/)).toBeVisible();
  expect(facts()).toHaveTextContent("Time so far3 seconds");
  await pass(1500);
  expect(facts()).toHaveTextContent("Time so far5 seconds");
  await pass(1500);
  expect(screen.getByText(/^Trial complete/)).toBeVisible();
  await pass(60_000);
  expect(fetchMock).toHaveBeenCalledTimes(3);
});

test("accepts the moment when all results are in but the trial has not ended", async () => {
  await open(async () => json({ ...storedTrial, status: "running_judges", finished_at: null }));
  expect(screen.getByText(/judges are working/)).toBeVisible();
});

test("announces a new stage in the same live region", async () => {
  await open(
    async () => json(running),
    async () => json(storedTrial),
  );
  const status = screen.getByRole("status");
  expect(status).toHaveTextContent(/advocates are preparing/);
  await pass(1500);
  expect(screen.getByRole("status")).toBe(status);
  expect(status).toHaveTextContent(/Trial complete/);
});

test("keeps showing progress when the connection drops, and recovers", async () => {
  await open(
    async () => json(running),
    async () => Promise.reject(new TypeError("offline")),
    async () => json({ detail: { code: "storage_unavailable" } }, 503),
    async () => json(storedTrial),
  );
  await pass(1500);
  expect(screen.getByRole("alert")).toHaveTextContent(/isn’t up to date.*trying again/i);
  expect(screen.getByText(/advocates are preparing/)).toBeVisible();
  await pass(5000);
  expect(screen.getByRole("alert")).toBeVisible();
  await pass(5000);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByText(/^Trial complete/)).toBeVisible();
});

test("asks again by itself when the first request fails", async () => {
  await open(
    async () => json({ detail: { code: "storage_unavailable" } }, 503),
    async () => json(storedTrial),
  );
  expect(screen.getByRole("alert")).toHaveTextContent(/couldn’t be loaded/);
  await pass(5000);
  expect(screen.getByText(/^Trial complete/)).toBeVisible();
});

test("explains a trial that can't be found, without asking again", async () => {
  const { fetchMock } = await open(async () => json({ detail: { code: "trial_not_found" } }, 404));
  expect(screen.getByRole("alert")).toHaveTextContent(/no trial here/);
  expect(screen.getByRole("link", { name: "Your trials" })).toHaveAttribute("href", "/trials");
  await pass(60_000);
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

test("reports an ended session and stops asking", async () => {
  const { fetchMock, onEnd } = await open(
    async () => json(running),
    async () => json({ detail: { code: "session_ended" } }, 401),
  );
  await pass(1500);
  expect(onEnd).toHaveBeenCalledTimes(1);
  await pass(60_000);
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

test("stops asking when the page is left", async () => {
  const { fetchMock, unmount } = await open(async () => json(running));
  unmount();
  await pass(60_000);
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

test.each([
  ["reused", { ...recoveredTrial, recovery_allowed: true }, /^Recovered trial/],
  ["unknown", unknownOutcomeTrial, /^Trial failed/],
])("shows a trial with a %s result as such", async (_name, trial, message) => {
  await open(async () => json({ ...storedTrial, ...trial }));
  expect(screen.getByText(message)).toBeVisible();
  expect(screen.queryByText(/^Trial complete/)).not.toBeInTheDocument();
});

test("does not guess how long an interrupted trial took", async () => {
  await open(async () => json({ ...storedTrial, ...interruptedTrial, duration_ms: null }));
  expect(facts()).toHaveTextContent("Time takenUnknown");
});

test("refuses to show a trial that claims to be complete but isn't", async () => {
  await open(async () => json({ ...storedTrial, roles: trialFixture.roles.slice(1) }));
  expect(screen.getByRole("alert")).toHaveTextContent(/couldn’t be loaded/);
  expect(screen.queryByRole("article")).not.toBeInTheDocument();
});

test.each([
  ["running", running],
  ["finished", storedTrial],
])("has no detectable accessibility violations when %s", async (_state, trial) => {
  const { container } = await open(async () => json(trial));
  vi.useRealTimers();
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations).toEqual([]);
});

// Turn 9: the parts of the page, the case of the trial, and the reviewer's own judgment.
test("links to its parts, which come in reading order", async () => {
  await open(async () => json(storedTrial));
  const links = within(
    screen.getByRole("navigation", { name: "Parts of this trial" }),
  ).getAllByRole("link");
  expect(links.map((link) => link.textContent)).toEqual([
    "Judgments",
    "Advocate arguments",
    "Your judgment",
    "Execution details",
    "Export and rerun",
  ]);
  fireEvent.click(links[2]!);
  expect(screen.getByRole("heading", { name: "Your judgment" })).toHaveFocus();
});

test("shows the case that this trial used in a drawer, without leaving the page", async () => {
  const { fetchMock } = await open(
    async () => json(storedTrial),
    async () => json(caseFixture),
  );
  const opener = screen.getByRole("button", { name: "View case record" });
  opener.focus();
  fireEvent.click(opener);
  await pass(0);
  const drawer = screen.getByRole("dialog", { name: "Case record" });
  expect(fetchMock.mock.calls[1]![0]).toBe(`/api/trials/${trialId}/case`);
  expect(within(drawer).getByText("The missing kettle")).toBeVisible();
  expect(within(drawer).getByText("Rumors.")).toBeVisible();
  expect(verdicts()).toHaveLength(3);
  fireEvent.click(within(drawer).getByRole("button", { name: "Close" }));
  expect(opener).toHaveFocus();
});

test("explains when the case record can't be loaded, and tries again on request", async () => {
  await open(
    async () => json(storedTrial),
    async () => json({}, 503),
    async () => json(caseFixture),
  );
  fireEvent.click(screen.getByRole("button", { name: "View case record" }));
  await pass(0);
  const drawer = screen.getByRole("dialog");
  expect(within(drawer).getByRole("alert")).toHaveTextContent(/couldn’t be loaded/);
  fireEvent.click(within(drawer).getByRole("button", { name: "Try again" }));
  await pass(0);
  expect(within(drawer).getByText("The missing kettle")).toBeVisible();
});

test("replays the reviewer's saved judgment, apart from the AI's", async () => {
  const human_judgment = {
    verdict: "UNDECIDED",
    reasoning: "I need more time.",
    created_at: "2026-12-28T11:00:00Z",
    updated_at: "2026-12-28T11:00:00Z",
  };
  await open(async () => json({ ...storedTrial, human_judgment }));
  const mine = screen.getByRole("region", { name: "Your judgment" });
  expect(mine).toHaveTextContent("UNDECIDED");
  expect(mine).toHaveTextContent("I need more time.");
  expect(verdicts()).toEqual(["JUSTIFIED", "NOT JUSTIFIED", "JUSTIFIED"]);
});

test("asks for no judgment while a trial runs, and accepts none after it failed", async () => {
  const { unmount } = await open(async () => json(running));
  expect(screen.queryByRole("region", { name: "Your judgment" })).toBeNull();
  expect(screen.queryByRole("navigation", { name: "Parts of this trial" })).toBeNull();
  expect(screen.getByRole("button", { name: "View case record" })).toBeVisible();
  expect(screen.getByText(/You can reload or leave this page/)).toBeVisible();
  unmount();
  await open(async () => json({ ...storedTrial, ...unknownOutcomeTrial }));
  const mine = screen.getByRole("region", { name: "Your judgment" });
  expect(within(mine).queryByRole("radio")).toBeNull();
  expect(mine).toHaveTextContent(/no complete set/);
});

test("shortens the cost at the top and keeps the exact one in the details", async () => {
  const cost = { ...foreseen, known_usd: "0.00423817", complete: true };
  await open(async () => json({ ...storedTrial, simulated: false, cost }));
  expect(facts()).toHaveTextContent("Actual cost$0.0042");
  expect(facts()).toHaveTextContent("How much the model providers reported charging.");
  expect(facts()).not.toHaveTextContent("0.00423817");
  const details = screen.getByRole("region", { name: "Execution details", hidden: true });
  expect(details).toHaveTextContent("Actual cost$0.00423817");
});

test("doesn't explain charges for a simulated trial", async () => {
  await open(async () => json(storedTrial));
  expect(facts()).not.toHaveTextContent(/reported charging/);
});
