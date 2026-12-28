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
    label: `Synthetic model ${index + 1}`,
  })),
};
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const started = async () => json({ trial_id: trialId }, 202);
const refused = (status: number, code: string, detail = {}) => async () =>
  json({ detail: { code, ...detail } }, status);

beforeEach(() => window.history.replaceState(null, "", "/"));

async function open(
  replies: Array<() => Promise<Response>> = [started],
  access: "signed_in" | "unavailable" = "signed_in",
  list: unknown = models,
) {
  const queue = [...replies];
  const fetchMock = vi.fn<typeof fetch>(async (url) => {
    if (url === "/api/models") return json(list);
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
  return { starts, onEnd };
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
  const reuse = screen.getByRole("checkbox", { name: /Reuse an earlier argument/ });
  expect(reuse).not.toBeChecked();
  expect(reuse).toHaveAccessibleDescription(/same participant.*labeled/);
  fireEvent.click(reuse);
  fireEvent.change(screen.getByLabelText("What the fake model does"), {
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
  expect(button()).toHaveAccessibleDescription(/fake model.*costs nothing/);
});

test("offers no start with real models yet", async () => {
  await open([], "signed_in", { ...models, synthetic: false });
  const start = screen.getByRole("button", { name: "Start trial" });
  expect(start).toBeDisabled();
  expect(start).toHaveAccessibleDescription(/Real models can’t be used yet/);
});

test("explains why nothing can start without storage", async () => {
  await open([], "unavailable");
  const start = screen.getByRole("button", { name: "Start trial" });
  expect(start).toBeDisabled();
  expect(start).toHaveAccessibleDescription(/can’t save trials/);
});
