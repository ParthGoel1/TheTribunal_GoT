// FR-02, FR-03, NFR-05: choosing a configuration, and the public samples.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { expect, test, vi } from "vitest";
import { recoveredTrial, trialFixture } from "../results/fixture";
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
const valid = async () => json({ valid: true, issues: [] });

function stubFetch({
  list = async () => json(models),
  check = valid,
  sample = async () => json({ sample: true, trial: trialFixture }),
}: {
  list?: () => Promise<Response>;
  check?: () => Promise<Response>;
  sample?: () => Promise<Response>;
} = {}) {
  const fetchMock = vi.fn<typeof fetch>(async (url) => {
    if (url === "/api/models") return list();
    if (url === "/api/configuration-checks") return check();
    if (url === "/api/sample-trials") return sample();
    throw new Error(`Unexpected request: ${String(url)}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return {
    checks: () =>
      fetchMock.mock.calls
        .filter(([url]) => url === "/api/configuration-checks")
        .map(([, init]) => JSON.parse(String(init?.body))),
    samples: () =>
      fetchMock.mock.calls
        .filter(([url]) => url === "/api/sample-trials")
        .map(([, init]) => JSON.parse(String(init?.body))),
    urls: () => fetchMock.mock.calls.map(([url]) => String(url)),
  };
}

const modelSelects = () =>
  screen
    .getAllByRole<HTMLSelectElement>("combobox")
    .filter((select) => select !== screen.queryByLabelText("Sample to show"));

async function renderSetup(options?: Parameters<typeof stubFetch>[0]) {
  const requests = stubFetch(options);
  const view = render(<TrialSetup access="signed_out" />);
  await screen.findByRole("radio", { name: /Version 1/ });
  return { ...view, ...requests };
}

const chooseVersion2 = () => fireEvent.click(screen.getByRole("radio", { name: /Version 2/ }));
const choose = (role: string, model: string) =>
  fireEvent.change(screen.getByLabelText(role), { target: { value: model } });
const check = () => fireEvent.click(screen.getByRole("button", { name: "Check setup" }));

test("labels the models as placeholders", async () => {
  await renderSetup();
  expect(screen.getByText(/placeholder models/)).toBeVisible();
});

test("version 1 assigns one model to all seven roles", async () => {
  const { checks } = await renderSetup();
  expect(modelSelects()).toHaveLength(1);
  choose("Model for all seven roles", "synthetic/model-3");
  check();
  expect(await screen.findByText("This setup is valid.")).toBeVisible();
  const [body] = checks();
  expect(body.mode).toBe("single_model");
  expect(Object.keys(body.assignments)).toHaveLength(7);
  expect(new Set(Object.values(body.assignments))).toEqual(new Set(["synthetic/model-3"]));
});

test("version 2 starts with seven different models, grouped by role", async () => {
  const { checks } = await renderSetup();
  chooseVersion2();
  expect(modelSelects()).toHaveLength(7);
  for (const [group, count] of [
    ["Defence", 2],
    ["Prosecution", 2],
    ["Judges", 3],
  ] as const) {
    const fields = screen.getByRole("group", { name: group });
    expect(within(fields).getAllByRole("combobox")).toHaveLength(count);
  }
  check();
  expect(await screen.findByText("This setup is valid.")).toBeVisible();
  expect(new Set(Object.values(checks()[0].assignments)).size).toBe(7);
});

test("marks both roles that share a model and sends nothing until fixed", async () => {
  const { checks } = await renderSetup();
  chooseVersion2();
  choose("Judge C", "synthetic/model-1");
  for (const role of ["Jon Snow", "Judge C"]) {
    expect(screen.getByLabelText(role)).toBeInvalid();
    expect(screen.getByLabelText(role)).toHaveAccessibleDescription(/different model/);
  }
  expect(screen.getByLabelText("Judge A")).toBeValid();

  check();
  expect(screen.getByRole("alert")).toHaveTextContent("2 roles");
  expect(screen.getByLabelText("Jon Snow")).toHaveFocus();
  expect(checks()).toHaveLength(0);

  choose("Judge C", "synthetic/model-8");
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(screen.getByLabelText("Jon Snow")).toBeValid();
  check();
  expect(await screen.findByText("This setup is valid.")).toBeVisible();
});

test("requires a model for every role", async () => {
  const { checks } = await renderSetup();
  chooseVersion2();
  choose("Grey Worm", "");
  check();
  expect(screen.getByLabelText("Grey Worm")).toBeInvalid();
  expect(screen.getByRole("alert")).toHaveTextContent("1 role");
  expect(checks()).toHaveLength(0);
});

test("keeps each version's choices when switching", async () => {
  await renderSetup();
  chooseVersion2();
  choose("Judge C", "synthetic/model-8");
  fireEvent.click(screen.getByRole("radio", { name: /Version 1/ }));
  chooseVersion2();
  expect(screen.getByLabelText("Judge C")).toHaveValue("synthetic/model-8");
});

test("shows the server's reasons when it disagrees", async () => {
  const issue = {
    path: "assignments.judge_a",
    code: "unapproved_model",
    message: "Choose a model from the approved list",
  };
  await renderSetup({ check: async () => json({ valid: false, issues: [issue] }) });
  check();
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Judge A: Choose a model from the approved list");
  expect(screen.queryByText("This setup is valid.")).not.toBeInTheDocument();
});

test.each([
  ["the network fails", async () => Promise.reject(new TypeError("offline"))],
  ["the server fails", async () => json({}, 500)],
  ["the answer is malformed", async () => json({ issues: [] })],
])("never reports a valid setup when %s", async (_case, reply) => {
  await renderSetup({ check: reply });
  check();
  expect(await screen.findByRole("alert")).toHaveTextContent("couldn’t be checked");
  expect(screen.queryByText("This setup is valid.")).not.toBeInTheDocument();
});

test("ignores an answer about a setup that has since changed", async () => {
  let answer: (response: Response) => void = () => {};
  await renderSetup({ check: () => new Promise((resolve) => (answer = resolve)) });
  check();
  choose("Model for all seven roles", "synthetic/model-2");
  answer(await valid());
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(screen.queryByText("This setup is valid.")).not.toBeInTheDocument();
});

test("cannot start a trial without signing in, even with a valid setup", async () => {
  const { urls } = await renderSetup();
  check();
  await screen.findByText("This setup is valid.");
  const start = screen.getByRole("button", { name: "Start trial" });
  expect(start).toBeDisabled();
  expect(start).toHaveAccessibleDescription(/Sign in/);
  fireEvent.click(start);
  expect(new Set(urls())).toEqual(new Set(["/api/models", "/api/configuration-checks"]));
});

test("two names of one model are not offered as two different models", async () => {
  const twin = { ...models.models[0]!, id: "synthetic/model-1-dated", label: "Same model, dated" };
  const list = { ...models, models: [models.models[0]!, twin, ...models.models.slice(1)] };
  stubFetch({ list: async () => json(list) });
  render(<TrialSetup access="signed_out" />);
  fireEvent.click(await screen.findByRole("radio", { name: /Version 2/ }));
  expect(screen.getByLabelText("Tyrion Lannister")).toHaveValue("synthetic/model-2");
  choose("Judge C", "synthetic/model-1-dated");
  expect(screen.getByLabelText("Judge C")).toHaveAccessibleDescription(
    "Each role needs a different model",
  );
  expect(screen.getByLabelText("Jon Snow")).toBeInvalid();
});

test("says why a model without a reviewed identity can’t be chosen", async () => {
  const unknown = { ...models.models[0]!, underlying_model: null, problem: "unidentified" };
  stubFetch({ list: async () => json({ ...models, models: [unknown, ...models.models.slice(1)] }) });
  render(<TrialSetup access="signed_out" />);
  const option = await screen.findByRole("option", { name: /Synthetic model 1/ });
  expect(option).toHaveTextContent("not identified yet");
  expect(option).toBeDisabled();
});

test("explains when models cannot be loaded and lets the user retry", async () => {
  let attempts = 0;
  stubFetch({ list: async () => (attempts++ === 0 ? json({}, 500) : json(models)) });
  render(<TrialSetup access="signed_out" />);
  expect(await screen.findByRole("alert")).toHaveTextContent("models couldn’t be loaded");
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("radio", { name: /Version 1/ })).toBeVisible();
});

test("has no detectable accessibility violations, including with errors", async () => {
  const { container } = await renderSetup();
  chooseVersion2();
  choose("Judge C", "synthetic/model-1");
  check();
  await waitFor(() => expect(screen.getByRole("alert")).toBeVisible());
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations).toEqual([]);
});

const showSample = () =>
  fireEvent.click(screen.getByRole("button", { name: "Show sample results" }));
const results = () => screen.queryByRole("region", { name: "Sample results" });

test("shows sample results only when asked", async () => {
  const { urls } = await renderSetup();
  expect(urls()).toEqual(["/api/models"]);
  expect(results()).not.toBeInTheDocument();
  showSample();
  expect(await screen.findByRole("region", { name: "Sample results" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Start trial" })).toBeDisabled();
});

test("does not request a sample for an invalid setup", async () => {
  const { urls } = await renderSetup();
  chooseVersion2();
  choose("Judge C", "synthetic/model-1");
  showSample();
  expect(screen.getByRole("alert")).toHaveTextContent("2 roles");
  expect(screen.getByLabelText("Jon Snow")).toHaveFocus();
  expect(urls()).not.toContain("/api/sample-trials");
});

test("removes sample results when the setup changes", async () => {
  await renderSetup();
  showSample();
  await screen.findByRole("region", { name: "Sample results" });
  chooseVersion2();
  expect(results()).not.toBeInTheDocument();
});

test.each([
  ["the request fails", async () => json({}, 500)],
  ["the reply isn't marked as a sample", async () => json({ trial: trialFixture })],
  [
    "the trial didn't complete",
    async () => json({ sample: true, trial: { ...trialFixture, status: "failed" } }),
  ],
  [
    "a result is missing",
    async () =>
      json({ sample: true, trial: { ...trialFixture, roles: trialFixture.roles.slice(1) } }),
  ],
])("shows an error instead of results when %s", async (_case, sample) => {
  await renderSetup({ sample });
  showSample();
  expect(await screen.findByRole("alert")).toHaveTextContent("sample results couldn’t be loaded");
  expect(results()).not.toBeInTheDocument();
});

test("asks for the chosen kind of sample", async () => {
  const { samples } = await renderSetup({
    sample: async () => json({ sample: true, trial: recoveredTrial }),
  });
  const picker = screen.getByLabelText("Sample to show");
  expect(picker).toHaveDisplayValue("Completed trial");
  fireEvent.change(picker, { target: { value: "recovered" } });
  showSample();
  expect(await screen.findByText(/^Recovered trial/)).toBeVisible();
  expect(samples()).toEqual([expect.objectContaining({ scenario: "recovered" })]);

  fireEvent.change(picker, { target: { value: "judge_failed" } });
  expect(results()).not.toBeInTheDocument();
});

test("does not show a trial that hides a reused argument", async () => {
  const hidden = { ...recoveredTrial, status: "completed" };
  await renderSetup({ sample: async () => json({ sample: true, trial: hidden }) });
  showSample();
  expect(await screen.findByRole("alert")).toHaveTextContent("couldn’t be loaded");
});

test("offers no sample beside real models", async () => {
  await renderSetup({ list: async () => json({ ...models, synthetic: false }) });
  expect(screen.queryByRole("button", { name: "Show sample results" })).not.toBeInTheDocument();
  expect(screen.queryByLabelText("Sample to show")).not.toBeInTheDocument();
  expect(screen.queryByText(/placeholder models/)).not.toBeInTheDocument();
});

// FR-02; AC-03: models that can't be used.
test.each([
  ["not_approved", /not approved yet/],
  ["unavailable", /unavailable/],
  ["unpriced", /price unknown/],
  ["no_provider", /no approved provider/],
  ["incompatible", /doesn’t support what a trial needs/],
  ["something_new", /can’t be used/],
])("explains a model that is %s and doesn’t offer it", async (problem, reason) => {
  const [first, ...rest] = models.models;
  const list = { ...models, models: [{ ...first!, problem }, ...rest] };
  await renderSetup({ list: async () => json(list) });
  const option = screen.getByRole<HTMLOptionElement>("option", { name: /Synthetic model 1/ });
  expect(option).toBeDisabled();
  expect(option).toHaveTextContent(reason);
  expect(screen.getByLabelText("Model for all seven roles")).toHaveValue("synthetic/model-2");
  chooseVersion2();
  expect(modelSelects().map((select) => select.value)).not.toContain("synthetic/model-1");
});
