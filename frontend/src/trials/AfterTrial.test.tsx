// FR-12, FR-13, FR-16, NFR-03, NFR-05; AC-12, AC-13, AC-16: downloading a trial and running it again.
import { fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { SessionEnd } from "../session/session";
import { AfterTrial } from "./AfterTrial";
import { laterId, storedTrial, trialId } from "./fixture";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const refused =
  (status: number, code: string, detail = {}) =>
  async () =>
    json({ detail: { code, ...detail } }, status);
const assignments = Object.fromEntries(storedTrial.roles.map((r) => [r.role_id, r.model]));
const estimate = {
  synthetic: false,
  estimated_usd: "0.0139",
  maximum_usd: "0.1159",
  refusal: null as string | null,
};
const plan = { mode: "seven_models", assignments, simulated: false, obstacles: [], schedule_changed: false, estimate };
const started = async () => json({ trial_id: laterId }, 202);

beforeEach(() => window.history.replaceState(null, "", `/trials/${trialId}`));
afterEach(() => vi.restoreAllMocks());

function open(answers: Record<string, Array<() => Promise<Response>>> = {}) {
  const queues: typeof answers = { plan: [async () => json(plan)], start: [started], ...answers };
  const next = (name: string) => {
    const queue = queues[name] ?? [];
    return (queue.length > 1 ? queue.shift()! : queue[0]!)();
  };
  const fetchMock = vi.fn<typeof fetch>(async (url, init) => {
    const name = String(url).split("/").at(-1)!;
    if (name === "rerun") return next(init?.method === "POST" ? "start" : "plan");
    return next(name);
  });
  vi.stubGlobal("fetch", fetchMock);
  const onEnd = vi.fn();
  const view = render(
    <SessionEnd value={onEnd}>
      <AfterTrial trial={storedTrial} />
    </SessionEnd>,
  );
  const starts = () =>
    fetchMock.mock.calls
      .filter(([, init]) => init?.method === "POST")
      .map(([, init]) => JSON.parse(String(init?.body)));
  return { ...view, fetchMock, onEnd, starts };
}

const ask = async () => {
  fireEvent.click(screen.getByRole("button", { name: "Rerun trial" }));
  return screen.findByRole("dialog", { name: "Rerun this trial?" });
};
const confirm = () => screen.findByRole("button", { name: /^Start (paid|simulated) rerun$/ });

// Downloads

function catchDownload() {
  const saved: Array<{ name: string; blob: Blob }> = [];
  let blob: Blob;
  vi.stubGlobal(
    "URL",
    Object.assign(URL, {
      createObjectURL: (content: Blob) => ((blob = content), "blob:test"),
      revokeObjectURL: vi.fn(),
    }),
  );
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push({ name: this.download, blob });
  });
  return saved;
}

test.each([
  ["Download trial protocol", "protocol"],
  ["Download model-call ledger", "ledger"],
])("%s saves exactly what the server sent", async (name, kind) => {
  const saved = catchDownload();
  const content = '{\n  "amount": "0.00130445"\n}\n';
  const { fetchMock } = open({
    [kind]: [
      async () =>
        new Response(content, {
          headers: { "Content-Disposition": `attachment; filename="tribunal-${kind}-x.json"` },
        }),
    ],
  });
  fireEvent.click(screen.getByRole("button", { name }));
  expect(await screen.findByText(/^Downloaded tribunal-/)).toHaveTextContent(
    `tribunal-${kind}-x.json`,
  );
  expect(fetchMock.mock.calls).toHaveLength(1);
  expect(fetchMock.mock.calls[0]![0]).toBe(`/api/trials/${trialId}/${kind}`);
  expect(saved.map((file) => file.name)).toEqual([`tribunal-${kind}-x.json`]);
  expect(await saved[0]!.blob.text()).toBe(content);
});

test("says what the files leave out and that they stay private", () => {
  open();
  const part = screen.getByRole("heading", { name: "Download the records" }).parentElement!;
  expect(part).toHaveTextContent(/Your own judgment isn’t included/);
  expect(part).toHaveTextContent(/don’t share/);
});

test("explains a failed download and ends an ended session", async () => {
  const saved = catchDownload();
  const { onEnd } = open({
    protocol: [refused(503, "storage_unavailable"), refused(401, "session_ended")],
  });
  const button = screen.getByRole("button", { name: "Download trial protocol" });
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent(/couldn’t be downloaded/);
  fireEvent.click(button);
  await vi.waitFor(() => expect(onEnd).toHaveBeenCalled());
  expect(saved).toEqual([]);
});

// Rerun

test("explains how a rerun differs from opening the trial again", () => {
  const { fetchMock } = open();
  const part = screen.getByRole("heading", { name: "Run this setup again" }).parentElement!;
  expect(part).toHaveTextContent(/Opening this page only shows the saved results/);
  expect(part).toHaveTextContent(/new trial/);
  expect(fetchMock).not.toHaveBeenCalled();
});

test("shows the setup and the current cost, and starts nothing before the confirmation", async () => {
  const { starts } = open();
  const dialog = await ask();
  await confirm();
  expect(dialog).toHaveTextContent("Version 2: Multi-model Tribunal");
  for (const role of storedTrial.roles) expect(dialog).toHaveTextContent(role.model);
  expect(dialog).toHaveTextContent("Estimated cost$0.0139");
  expect(dialog).toHaveTextContent("Reserved amount$0.1159");
  expect(dialog).toHaveTextContent(/temporarily set aside/);
  expect(dialog).toHaveTextContent(/costs money again/);
  expect(dialog).toHaveTextContent(/can be different/);
  expect(dialog).toHaveTextContent(/judgment .* stay as they are/);
  expect(starts()).toEqual([]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(starts()).toEqual([]);
});

test("starts one new trial after the confirmation and opens it", async () => {
  const { starts } = open();
  await ask();
  const button = await confirm();
  fireEvent.click(button);
  fireEvent.click(button);
  await vi.waitFor(() => expect(window.location.pathname).toBe(`/trials/${laterId}`));
  expect(starts()).toEqual([
    { request_id: expect.stringMatching(/^[0-9a-f-]{36}$/), confirmed: true },
  ]);
  expect(window.history.state).toEqual({ rerun: true });
});

test("a simulated rerun is called simulated and costs nothing", async () => {
  open({
    plan: [async () => json({ ...plan, simulated: true, estimate: { ...estimate, synthetic: true } })],
  });
  const dialog = await ask();
  expect(await confirm()).toHaveTextContent("Start simulated rerun");
  expect(dialog).toHaveTextContent(/costs nothing/);
  expect(dialog).not.toHaveTextContent(/costs money again/);
});

test("repeats an unclear start with the same number, so it can't start two", async () => {
  const { starts } = open({ start: [async () => Promise.reject(new TypeError("lost")), started] });
  await ask();
  fireEvent.click(await confirm());
  expect(await screen.findByRole("alert")).toHaveTextContent(/isn’t clear whether/);
  fireEvent.click(await confirm());
  await vi.waitFor(() => expect(starts()).toHaveLength(2));
  expect(starts()[0]).toEqual(starts()[1]);
});

test("explains why a trial can't be run again, and offers no start", async () => {
  const obstacles = [
    { code: "model_unavailable", message: "No longer approved or available: test/x.", role_ids: ["judge_a"] },
    { code: "case_changed", message: "The case has changed since this trial.", role_ids: [] },
  ];
  open({ plan: [async () => json({ ...plan, obstacles, estimate: null })] });
  const dialog = await ask();
  expect(await within(dialog).findByRole("alert")).toHaveTextContent(/can’t be run again/);
  expect(dialog).toHaveTextContent("No longer approved or available: test/x.");
  expect(dialog).toHaveTextContent("The case has changed since this trial.");
  expect(dialog).toHaveTextContent(/never replaces a model/);
  expect(screen.queryByRole("button", { name: /^Start/ })).not.toBeInTheDocument();
});

test("shows what became impossible between the look and the start", async () => {
  const obstacles = [{ code: "case_changed", message: "The case has changed.", role_ids: [] }];
  open({ start: [refused(409, "rerun_incompatible", { obstacles })] });
  const dialog = await ask();
  fireEvent.click(await confirm());
  await vi.waitFor(() => expect(dialog).toHaveTextContent("The case has changed."));
  expect(screen.queryByRole("button", { name: /^Start/ })).not.toBeInTheDocument();
});

test("offers no start if the budget doesn't cover it", async () => {
  open({
    plan: [async () => json({ ...plan, estimate: { ...estimate, refusal: "budget_refused" } })],
  });
  const dialog = await ask();
  expect(await within(dialog).findByRole("alert")).toHaveTextContent(/isn’t enough budget/);
  expect(screen.queryByRole("button", { name: /^Start/ })).not.toBeInTheDocument();
});

test.each([
  ["budget_refused", 409, /isn’t enough budget/],
  ["trial_limit_reached", 429, /as many trials as one day allows/],
  ["tribunal_busy", 409, /Another trial is running/],
])("explains a start refused with %s", async (code, status, reason) => {
  open({ start: [refused(status, code)] });
  await ask();
  fireEvent.click(await confirm());
  expect(await screen.findByRole("alert")).toHaveTextContent(reason);
  expect(window.location.pathname).toBe(`/trials/${trialId}`);
});

test("leads to a trial that is already running", async () => {
  open({ start: [refused(409, "active_trial", { trial_id: laterId })] });
  await ask();
  fireEvent.click(await confirm());
  await vi.waitFor(() => expect(window.location.pathname).toBe(`/trials/${laterId}`));
  expect(window.history.state).toEqual({ redirected: true });
});

test("can check again after a lost connection, and reports an ended session", async () => {
  const { onEnd } = open({
    plan: [
      async () => Promise.reject(new TypeError("offline")),
      async () => json(plan),
    ],
    start: [refused(401, "session_ended")],
  });
  const dialog = await ask();
  expect(await within(dialog).findByRole("alert")).toHaveTextContent(/couldn’t be checked/);
  fireEvent.click(within(dialog).getByRole("button", { name: "Try again" }));
  fireEvent.click(await confirm());
  await vi.waitFor(() => expect(onEnd).toHaveBeenCalled());
});

test("has no detectable accessibility violations", async () => {
  const { container } = open();
  await ask();
  await confirm();
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations).toEqual([]);
});

test.each([true, false])("says before a rerun whether the schedule changed (%s)", async (changed) => {
  open({ plan: [async () => json({ ...plan, schedule_changed: changed })] });
  const dialog = await ask();
  await confirm();
  const note = /Calls are now sent on a different schedule.*the same questions/;
  if (changed) expect(dialog).toHaveTextContent(note);
  else expect(dialog).not.toHaveTextContent(note);
});
