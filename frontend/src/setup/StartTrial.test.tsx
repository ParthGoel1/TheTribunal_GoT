// FR-04, FR-08, FR-19, NFR-05; AC-05, AC-17, AC-23: starting a stored trial from the form.
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { SessionEnd } from "../session/session";
import { trialId } from "../trials/fixture";
import { TrialSetup } from "./TrialSetup";

const models = {
  version: "synthetic-1",
  synthetic: true,
  models: Array.from({ length: 8 }, (_, index) => ({
    id: `synthetic/model-${index + 1}`,
    underlying_model: `synthetic/model-${index + 1}`,
    label: `Synthetic model ${index + 1}`,
    problem: null as string | null,
  })),
};
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const roughly = {
  synthetic: true,
  estimated_usd: "0.02140000",
  maximum_usd: "0.15671000",
  refusal: null,
};
const live = { ...models, synthetic: false };
const started = async () => json({ trial_id: trialId }, 202);
const refused =
  (status: number, code: string, detail = {}) =>
  async () =>
    json({ detail: { code, ...detail } }, status);

beforeEach(() => window.history.replaceState(null, "", "/"));

async function open(
  replies: Array<() => Promise<Response>> = [started],
  access: "signed_in" | "signed_out" | "unavailable" = "signed_in",
  list: unknown = models,
  estimate: () => Promise<Response> = async () => json(roughly),
) {
  const queue = [...replies];
  const fetchMock = vi.fn<typeof fetch>(async (url) => {
    if (url === "/api/models") return json(list);
    if (url === "/api/trial-estimates") return estimate();
    if (url === "/api/trials") return (queue.shift() ?? started)();
    throw new Error(`Unexpected request: ${String(url)}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  const onEnd = vi.fn();
  render(
    <SessionEnd value={onEnd}>
      <TrialSetup access={access} />
    </SessionEnd>,
  );
  await screen.findByRole("radio", { name: /Version 1/ });
  const starts = () =>
    fetchMock.mock.calls
      .filter(([url]) => url === "/api/trials")
      .map(([, init]) => JSON.parse(String(init?.body)));
  const estimates = () => fetchMock.mock.calls.filter(([url]) => url === "/api/trial-estimates");
  return { starts, onEnd, estimates };
}
const button = () => screen.getByRole("button", { name: "Start simulated trial" });
const press = () => fireEvent.click(button());
const address = () => window.location.pathname;

test("starts the chosen setup and opens the trial", async () => {
  const { starts } = await open();
  fireEvent.click(screen.getByRole("radio", { name: /Version 2/ }));
  press();
  await vi.waitFor(() => expect(address()).toBe(`/trials/${trialId}`));
  expect(starts()).toHaveLength(1);
  const [start] = starts();
  expect(start).toMatchObject({
    mode: "seven_models",
    recovery_allowed: false,
    behavior: "completed",
  });
  expect(new Set(Object.values(start.assignments)).size).toBe(7);
  expect(start.request_id).toMatch(/^[0-9a-f-]{36}$/);
});

test("nothing starts by itself, and reuse is off until chosen", async () => {
  const { starts } = await open();
  expect(starts()).toHaveLength(0);
  const reuse = screen.getByRole("checkbox", { name: /Reuse an earlier argument/, hidden: true });
  expect(reuse).not.toBeChecked();
  expect(reuse.closest("details")).not.toHaveAttribute("open");
  expect(reuse).toHaveAccessibleDescription(/same participant.*labeled/);
  fireEvent.click(reuse);
  expect(screen.getByText(/^Advanced options/)).toHaveTextContent("argument reuse is on");
  fireEvent.change(screen.getByLabelText("Simulation scenario"), {
    target: { value: "advocate_failed" },
  });
  press();
  await vi.waitFor(() => expect(starts()).toHaveLength(1));
  expect(starts()[0]).toMatchObject({ recovery_allowed: true, behavior: "advocate_failed" });
});

test("a double click starts one trial", async () => {
  const { starts } = await open();
  press();
  press();
  await vi.waitFor(() => expect(address()).toBe(`/trials/${trialId}`));
  expect(starts()).toHaveLength(1);
});

test("leads to the trial that is already running", async () => {
  await open([refused(409, "active_trial", { trial_id: trialId })]);
  press();
  await vi.waitFor(() => expect(address()).toBe(`/trials/${trialId}`));
  expect(window.history.state).toEqual({ redirected: true });
});

test("repeats a lost request as the same start, and a new setup as another", async () => {
  const lost = async () => Promise.reject(new TypeError("offline"));
  const { starts } = await open([lost, lost, lost]);
  press();
  expect(await screen.findByRole("alert")).toHaveTextContent(/It’s safe to try again/);
  press();
  await vi.waitFor(() => expect(starts()).toHaveLength(2));
  await screen.findByRole("alert");
  expect(starts()[1].request_id).toBe(starts()[0].request_id);
  fireEvent.click(screen.getByRole("radio", { name: /Version 2/ }));
  press();
  await vi.waitFor(() => expect(starts()).toHaveLength(3));
  expect(starts()[2].request_id).not.toBe(starts()[0].request_id);
});

test("treats an error from something in between as an unknown outcome", async () => {
  const { starts } = await open([async () => new Response("Bad gateway", { status: 502 })]);
  press();
  expect(await screen.findByRole("alert")).toHaveTextContent(/isn’t clear whether/);
  press();
  await vi.waitFor(() => expect(starts()).toHaveLength(2));
  expect(starts()[1].request_id).toBe(starts()[0].request_id);
});

test.each([
  ["case files are missing", 503, "case_assets_missing", /case files/],
  ["case files were altered", 503, "case_assets_invalid", /case files/],
  ["storage is unavailable", 503, "storage_unavailable", /can’t be saved/],
  ["another trial is running", 409, "tribunal_busy", /Another trial is running/],
  ["the budget is used up", 409, "budget_refused", /isn’t enough budget/],
  ["the day’s trials are used up", 429, "trial_limit_reached", /as many trials as one day/],
  ["real models are off", 503, "live_models_unavailable", /Real models can’t be used now/],
  ["the other trial just ended", 409, "try_again", /just finished/],
])("explains why nothing started when %s", async (_name, status, code, message) => {
  await open([refused(status, code)]);
  press();
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(address()).toBe("/");
  expect(button()).toBeEnabled();
});

test("shows the server's reasons when it rejects the setup", async () => {
  const issues = [{ path: "assignments.judge_a", code: "x", message: "Choose a model" }];
  await open([refused(422, "configuration_invalid", { issues })]);
  press();
  expect(await screen.findByRole("alert")).toHaveTextContent("Judge A: Choose a model");
});

test("sends nothing for an invalid setup", async () => {
  const { starts } = await open();
  fireEvent.change(screen.getByLabelText("Model for all seven roles"), { target: { value: "" } });
  press();
  expect(screen.getByRole("alert")).toHaveTextContent(/different choice/);
  expect(starts()).toHaveLength(0);
});

test("reports an ended session", async () => {
  const { onEnd } = await open([refused(401, "session_ended")]);
  press();
  await vi.waitFor(() => expect(onEnd).toHaveBeenCalledTimes(1));
});

test("says plainly that the trial is simulated and free", async () => {
  await open();
  expect(button()).toHaveAccessibleDescription(/placeholder responses.*costs nothing/);
});

test("starts a trial with real models without any simulation control", async () => {
  const { starts } = await open([started], "signed_in", live);
  expect(screen.queryByLabelText("Simulation scenario")).toBeNull();
  const start = screen.getByRole("button", { name: "Start paid trial" });
  expect(start).toHaveAccessibleDescription(/real models.*costs money/i);
  fireEvent.click(start);
  await vi.waitFor(() => expect(starts()).toHaveLength(1));
  expect(starts()[0]).not.toHaveProperty("behavior");
});

// NFR-05: with real models there are no public samples, so the page must not promise them.
test("promises visitors samples only where there are some", async () => {
  await open([], "signed_out", live);
  expect(screen.queryByText(/sample/i)).toBeNull();
  expect(screen.getByText("Choose a version to see which models take part.")).toBeVisible();
});

test("offers visitors samples with the simulated models", async () => {
  await open([], "signed_out");
  expect(screen.getByText(/then look at sample results/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Show sample results" })).toBeVisible();
});

// FR-10; AC-27: costs before the start.
test("shows the estimate and the maximum of a paid trial", async () => {
  await open([], "signed_in", live, async () => json({ ...roughly, synthetic: false }));
  const cost = await screen.findByRole("region", { name: "Cost of this trial" });
  await vi.waitFor(() => expect(cost).toHaveTextContent("Estimated cost$0.0214"));
  expect(cost).toHaveTextContent("Reserved amount$0.1568");
  expect(cost).toHaveTextContent("How much this trial is expected to cost.");
  expect(cost).toHaveTextContent(
    "Money temporarily set aside for longer responses and possible retries. Unused amounts are released after the trial, except for unresolved charges.",
  );
  expect(cost).toHaveTextContent(/The provider sets the real cost, which could be higher/);
  expect(cost).not.toHaveTextContent(/maximum|at most|guarantee/i);
  expect(cost).not.toHaveTextContent(/invented/);
});

test("never presents simulated prices as real ones", async () => {
  await open();
  const cost = await screen.findByRole("region", { name: "Cost of this trial" });
  await vi.waitFor(() => expect(cost).toHaveTextContent("$0.0214"));
  expect(cost).toHaveTextContent(/costs nothing/);
  expect(cost).toHaveTextContent(/invented prices/);
});

test.each([
  ["budget_refused", /isn’t enough budget/],
  ["trial_limit_reached", /as many trials as one day/],
])("announces before the start that %s", async (refusal, message) => {
  await open([], "signed_in", live, async () => json({ ...roughly, synthetic: false, refusal }));
  expect(await screen.findByText(message)).toBeVisible();
});

test("a new setup gets a new estimate, and a broken one none", async () => {
  const { estimates } = await open();
  await vi.waitFor(() => expect(estimates()).toHaveLength(1));
  fireEvent.click(screen.getByRole("radio", { name: /Version 2/ }));
  await vi.waitFor(() => expect(estimates()).toHaveLength(2));
  expect(JSON.parse(String(estimates()[1]![1]?.body)).mode).toBe("seven_models");
  fireEvent.change(screen.getByLabelText(/^Judge A/), { target: { value: "" } });
  expect(screen.getByText(/once every role has a model/)).toBeVisible();
  expect(estimates()).toHaveLength(2);
});

test("says when the cost can’t be calculated", async () => {
  await open([], "signed_in", live, refused(503, "case_assets_missing"));
  expect(await screen.findByText(/cost couldn’t be calculated/)).toBeVisible();
});

test("names a model that can’t hold the prompt", async () => {
  const issues = [{ path: "assignments.judge_a", code: "context_too_small", message: "Too small" }];
  await open([], "signed_in", live, refused(422, "configuration_invalid", { issues }));
  expect(await screen.findByText(/Judge A: Too small/)).toBeVisible();
});

test("nobody is asked for an estimate without signing in", async () => {
  const { estimates } = await open([], "unavailable");
  expect(estimates()).toHaveLength(0);
});

test("explains why nothing can start without storage", async () => {
  await open([], "unavailable");
  expect(screen.queryByRole("button", { name: /^Start/ })).toBeNull();
  expect(screen.getByText(/can’t save trials/)).toBeVisible();
});

// DEC-65: the approved assignments come from the server's registry.
const roles = [
  "jon_snow",
  "tyrion_lannister",
  "daenerys_targaryen",
  "grey_worm",
  "judge_a",
  "judge_b",
  "judge_c",
];
const model = (n: number) => `synthetic/model-${n}`;
const defaults = {
  single_model: Object.fromEntries(roles.map((role) => [role, model(3)])),
  seven_models: Object.fromEntries(roles.map((role, index) => [role, model(8 - index)])),
};

test("starts with the approved model of every role, which can still be changed", async () => {
  await open([], "signed_in", { ...live, default_assignments: defaults });
  expect(screen.getByLabelText("Model for all seven roles")).toHaveValue(model(3));
  fireEvent.click(screen.getByRole("radio", { name: /Version 2/ }));
  expect(screen.getByLabelText("Jon Snow")).toHaveValue(model(8));
  expect(screen.getByLabelText(/^Judge C/)).toHaveValue(model(2));
  expect(screen.getByText(unsure)).toBeVisible();
  fireEvent.change(screen.getByLabelText("Jon Snow"), { target: { value: model(1) } });
  expect(screen.getByLabelText("Jon Snow")).toHaveValue(model(1));
});

const unsure =
  "Not sure which model to choose? The default selection has been tested with this case. You can start a trial without changing anything.";

test("doesn't start with an approved model that can't be used now", async () => {
  const list = live.models.map((each, index) =>
    index === 2 ? { ...each, problem: "unavailable" } : each,
  );
  await open([], "signed_in", { ...live, models: list, default_assignments: defaults });
  expect(screen.getByLabelText("Model for all seven roles")).toHaveValue(model(1));
  expect(screen.queryByText(unsure)).toBeNull(); // It would no longer be true.
});

test("says nothing about a tested selection where no real model is used", async () => {
  await open([], "signed_in", { ...models, default_assignments: defaults });
  expect(screen.queryByText(unsure)).toBeNull();
});

test("describes the chosen model in one sentence below its field", async () => {
  const known = [
    ["openai/gpt-oss-120b", "GPT-OSS 120B (registry label)"],
    ["google/gemini-3.1-flash-lite", "Gemini 3.1 Flash Lite (registry label)"],
  ].map(([id, label]) => ({ id, label, underlying_model: id, problem: null }));
  await open([], "signed_in", { ...live, models: [...known, ...live.models] });
  const field = screen.getByLabelText("Model for all seven roles");
  expect(field).toHaveAccessibleDescription(/from OpenAI/);
  expect(screen.getByRole("option", { name: "GPT-OSS 120B" })).toHaveValue("openai/gpt-oss-120b");
  fireEvent.change(field, { target: { value: "google/gemini-3.1-flash-lite" } });
  expect(field).toHaveAccessibleDescription(/Google/);
  fireEvent.change(field, { target: { value: model(1) } });
  expect(field).not.toHaveAccessibleDescription();
  expect(screen.getByRole("option", { name: "Synthetic model 1" })).toBeInTheDocument();
});

test("says in simulation mode that live trials can still be opened", async () => {
  await open();
  const notice = screen.getByText("Simulation mode.").closest("div");
  expect(notice).toHaveTextContent(/No AI is used here.*spends no money/);
  expect(notice).toHaveTextContent(/Live trials that were saved earlier can still be opened/);
});
