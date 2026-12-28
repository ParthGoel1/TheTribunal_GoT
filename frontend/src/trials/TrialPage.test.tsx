// FR-08, FR-11, FR-12, NFR-05; AC-05, AC-10, AC-12, AC-18: watching and replaying a stored trial.
import { act, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  interruptedTrial,
  recoveredTrial,
  runningTrial,
  trialFixture,
  unknownOutcomeTrial,
} from "../results/fixture";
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

test("replays a stored trial with one request and no polling", async () => {
  const { fetchMock } = await open(async () => json(storedTrial));
  expect(screen.getByText(/^Trial complete/)).toBeVisible();
  expect(screen.getAllByText(/^(NOT )?JUSTIFIED$/)).toHaveLength(3);
  await pass(60_000);
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([`/api/trials/${trialId}`]);
});

test("labels a simulated trial on the page and on every card", async () => {
  await open(async () => json(storedTrial));
  expect(screen.getByRole("heading", { level: 2, name: "Simulated trial" })).toBeVisible();
  expect(screen.getByText(/fake model wrote/)).toHaveTextContent(/No AI was used/);
  const cards = screen.getAllByRole("article");
  expect(cards).toHaveLength(7);
  for (const card of cards) expect(within(card).getByText("Simulated")).toBeVisible();
});

test("does not call a real trial simulated", async () => {
  const cost = { ...foreseen, known_usd: "0.03000000", complete: true };
  await open(async () => json({ ...storedTrial, simulated: false, cost }));
  expect(screen.getByRole("heading", { level: 2, name: "Trial" })).toBeVisible();
  expect(document.body).not.toHaveTextContent(/simulated|fake/i);
  expect(facts()).toHaveTextContent("Actual cost$0.03");
});

test("shows time, models, cost and version details", async () => {
  await open(async () => json(storedTrial));
  expect(facts()).toHaveTextContent("Version 2: seven different models");
  expect(facts()).toHaveTextContent("28 December 2026");
  expect(facts()).toHaveTextContent("12.3 seconds");
  expect(facts()).toHaveTextContent("Nothing was spent");
  expect(facts()).not.toHaveTextContent("$");
  expect(facts()).toHaveTextContent("abcdef012345");
  const jon = screen.getByRole("article", { name: "Jon Snow" });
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
  return screen.getByText("Call details").closest("details")!;
}

test("shows what a paid call used, and what it cost", async () => {
  const details = await openCall({});
  expect(details).toHaveTextContent("ProviderTest Provider");
  expect(details).toHaveTextContent("1,200 read, 300 written (120 of them for reasoning)");
  expect(details).toHaveTextContent("Actual cost$0.002, as the provider reported it");
  expect(details).toHaveTextContent("Estimated before the call$0.0021, with $0.0052 reserved");
  expect(details).toHaveTextContent("gen-1");
  expect(facts()).toHaveTextContent("Estimated before the start$0.0214, with $0.1567 reserved");
});

test("an unknown cost is neither zero nor an estimate", async () => {
  const cost = { ...call.cost, usd: null, status: "unknown" };
  const changes = { cost, provider_name: null, input_tokens: null, output_tokens: null };
  const details = await openCall({ ...changes, reasoning_tokens: null, finish_reason: null });
  expect(details).toHaveTextContent(
    "Actual costUnknown. The $0.0052 reserved for it counts until it is known",
  );
  expect(details).toHaveTextContent("ProviderUnknown");
  expect(details).toHaveTextContent("TokensUnknown");
});

test("a call that was never sent cost nothing, and nobody had to report that", async () => {
  const details = await openCall({ cost: { ...call.cost, usd: "0.00000000", status: "not_sent" } });
  expect(details).toHaveTextContent("Actual costNothing, because it was never sent");
});

test("a corrected cost says so", async () => {
  const details = await openCall({ cost: { ...call.cost, usd: "0.005", status: "corrected" } });
  expect(details).toHaveTextContent("Actual cost$0.005, corrected later");
});

test("a simulated trial shows no call costs", async () => {
  await open(async () => json(storedTrial));
  expect(screen.getByText(/A fake model wrote/)).toBeVisible();
  expect(screen.queryByText("Call details")).toBeNull();
  expect(facts()).not.toHaveTextContent(/estimated/i);
});

test("says when part of a real cost is unknown", async () => {
  const cost = { ...foreseen, known_usd: "0.01230000", complete: false };
  await open(async () => json({ ...storedTrial, simulated: false, cost }));
  expect(facts()).toHaveTextContent("At least $0.0123");
  expect(facts()).toHaveTextContent(/some costs are unknown/i);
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
