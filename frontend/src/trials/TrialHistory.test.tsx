// FR-12, FR-19, NFR-05; AC-12, AC-19 (part), AC-26: the reviewer's own trials.
import { fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { expect, test, vi } from "vitest";
import { SessionEnd } from "../session/session";
import { entry } from "./fixture";
import { TrialHistory } from "./TrialHistory";
import type { TrialEntry } from "./trials";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const page = (trials: TrialEntry[], next: string | null = null) => json({ trials, next });

function open(...replies: Array<() => Promise<Response>>) {
  const fetchMock = vi.fn<typeof fetch>();
  replies.forEach((reply) => fetchMock.mockImplementationOnce(reply));
  vi.stubGlobal("fetch", fetchMock);
  const onEnd = vi.fn();
  const view = render(
    <SessionEnd value={onEnd}>
      <TrialHistory />
    </SessionEnd>,
  );
  return { ...view, fetchMock, onEnd };
}

const foreseen = { estimated_usd: "0.02", maximum_usd: "0.15" };

test("lists each trial with its state, version, time, cost and origin", async () => {
  open(async () =>
    page([
      { ...entry, id: "a", judged: true },
      { ...entry, id: "b", status: "completed_recovered", reused_arguments: 1 },
      {
        ...entry,
        id: "c",
        mode: "single_model",
        models: ["synthetic/model-3"],
        status: "failed",
        error_category: "interrupted",
        duration_ms: null,
      },
      { ...entry, id: "d", status: "running_judges", finished_at: null },
      {
        ...entry,
        id: "e",
        simulated: false,
        cost: { ...foreseen, known_usd: "0.02", complete: false },
      },
    ]),
  );
  const items = await screen.findAllByRole("listitem");
  expect(items).toHaveLength(5);
  const [complete, recovered, failed, active, real] = items as [
    HTMLElement,
    HTMLElement,
    HTMLElement,
    HTMLElement,
    HTMLElement,
  ];
  expect(within(complete).getByRole("link")).toHaveAttribute("href", "/trials/a");
  expect(within(complete).getByRole("link")).toHaveTextContent("View trial");
  expect(within(complete).getByRole("link")).toHaveAccessibleName(/^View trial of 28 December 2026/);
  expect(within(complete).getByRole("heading")).toHaveTextContent(entry.case_title);
  expect(complete).toHaveTextContent("Started28 December 2026 at 16:00 GMT+5:30");
  expect(complete).toHaveTextContent("Models7 different models");
  expect(complete).toHaveTextContent("Judgment recorded");
  expect(recovered).not.toHaveTextContent("Judgment recorded");
  expect(complete).toHaveTextContent("Complete");
  expect(complete).toHaveTextContent("Simulated");
  expect(complete).toHaveTextContent("Version 2");
  expect(complete).toHaveTextContent("12.3 seconds");
  expect(recovered).toHaveTextContent("Recovered: 1 reused argument");
  expect(failed).toHaveTextContent("Failed: interrupted");
  expect(failed).toHaveTextContent("Version 1");
  expect(failed).toHaveTextContent("Time takenUnknown");
  expect(failed).toHaveTextContent("Modelsynthetic/model-3");
  expect(active).toHaveTextContent("In progress");
  expect(real).toHaveTextContent("At least $0.02");
  expect(real).toHaveTextContent("Some costs are unknown.");
  expect(real).toHaveTextContent("Live");
  expect(real).not.toHaveTextContent("Simulated");
});

test("gives trials started in the same minute different link names", async () => {
  open(async () =>
    page([
      { ...entry, id: "a", created_at: "2026-12-28T10:30:05Z" },
      { ...entry, id: "b", created_at: "2026-12-28T10:30:41Z" },
    ]),
  );
  const names = (await screen.findAllByRole("link")).map((link) =>
    link.getAttribute("aria-label"),
  );
  expect(new Set(names).size).toBe(2);
});

test("loads older trials on request and keeps the newer ones", async () => {
  const { fetchMock } = open(
    async () => page([{ ...entry, id: "new" }], "new"),
    async () => page([{ ...entry, id: "old" }]),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Show older trials" }));
  expect(await screen.findAllByRole("listitem")).toHaveLength(1);
  await vi.waitFor(() => expect(screen.getAllByRole("listitem")).toHaveLength(2));
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
    "/api/trials",
    "/api/trials?before=new",
  ]);
  expect(screen.queryByRole("button", { name: "Show older trials" })).not.toBeInTheDocument();
  await vi.waitFor(() => expect(screen.getAllByRole("link")[1]).toHaveFocus());
});

test("keeps the list when older trials can't be loaded", async () => {
  open(
    async () => page([{ ...entry, id: "new" }], "new"),
    async () => json({}, 503),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Show older trials" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/couldn’t be loaded/);
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Show older trials" })).toBeEnabled();
});

test("says so when there are no trials, and offers the next step", async () => {
  open(async () => page([]));
  expect(await screen.findByText(/haven’t started a trial/)).toBeVisible();
  expect(screen.getByRole("link", { name: "Configure a trial" })).toHaveAttribute(
    "href",
    "/new-trial",
  );
});

test("explains unavailable storage and lets the reviewer retry", async () => {
  open(
    async () => json({ detail: { code: "storage_unavailable" } }, 503),
    async () => page([entry]),
  );
  expect(await screen.findByRole("alert")).toHaveTextContent(/Trial storage is unavailable/);
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findAllByRole("listitem")).toHaveLength(1);
});

test("reports an ended session", async () => {
  const { onEnd } = open(async () => json({ detail: { code: "session_ended" } }, 401));
  await vi.waitFor(() => expect(onEnd).toHaveBeenCalledTimes(1));
});

test("has no detectable accessibility violations", async () => {
  const { container } = open(async () => page([entry], "x"));
  await screen.findAllByRole("listitem");
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations).toEqual([]);
});
