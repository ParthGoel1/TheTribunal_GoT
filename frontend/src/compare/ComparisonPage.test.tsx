// FR-12, FR-14, FR-19, NFR-05; AC-12, AC-14, AC-23: two saved trials beside each other.
import { fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { expect, test, vi } from "vitest";
import { recoveredTrial, trialFixture } from "../results/fixture";
import type { Attempt } from "../results/trial";
import { SessionEnd } from "../session/session";
import { laterId, laterTrial, storedTrial, trialId } from "../trials/fixture";
import type { StoredTrial } from "../trials/trials";
import { ComparisonPage } from "./ComparisonPage";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const foreseen = { estimated_usd: "0.02", maximum_usd: "0.15" };

function open(
  earlier: StoredTrial | number = storedTrial,
  later: StoredTrial | number = laterTrial,
  ids: [string, string] = [laterId, trialId],
) {
  const fetchMock = vi.fn<typeof fetch>(async (url) => {
    const answer = String(url).endsWith(trialId) ? earlier : later;
    return typeof answer === "number"
      ? json({ detail: { code: "trial_not_found" } }, answer)
      : json(answer);
  });
  vi.stubGlobal("fetch", fetchMock);
  const onEnd = vi.fn();
  const view = render(
    <SessionEnd value={onEnd}>
      <ComparisonPage ids={ids} />
    </SessionEnd>,
  );
  return { ...view, fetchMock, onEnd };
}

const table = async (name: string) => screen.findByRole("table", { name, hidden: true });
const row = async (name: string, header: string | RegExp) =>
  within(await table(name)).getByRole("rowheader", { name: header, hidden: true }).closest("tr")!;
const cells = (line: HTMLElement) =>
  within(line)
    .getAllByRole("cell", { hidden: true })
    .map((cell) => cell.textContent);

test("puts the earlier trial first, whichever was chosen first", async () => {
  open();
  const headers = within(await table("Summary")).getAllByRole("columnheader");
  expect(headers.map((header) => header.textContent)).toEqual([
    "Compared",
    expect.stringContaining("Earlier trial"),
    expect.stringContaining("Later trial"),
  ]);
  const links = screen.getAllByRole("link", { name: /Open the (earlier|later) trial/ });
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    `/trials/${trialId}`,
    `/trials/${laterId}`,
  ]);
  expect(cells(await row("Summary", "Version"))).toEqual([
    "Version 2: Multi-model Tribunal",
    "Version 1: Single-model Tribunal",
  ]);
  expect(cells(await row("Summary", "Models"))).toEqual(["7 different models", "synthetic/model-1"]);
  expect(cells(await row("Summary", "Started"))[0]).toContain("28 December 2026 at 16:00 GMT+5:30");
  expect(cells(await row("Summary", "Time taken"))).toEqual(["12.3 seconds", "20 seconds"]);
});

test("reads two saved trials and asks for nothing else", async () => {
  const { fetchMock } = open();
  await table("Summary");
  expect(fetchMock.mock.calls.map(([url]) => url).sort()).toEqual([
    `/api/trials/${trialId}`,
    `/api/trials/${laterId}`,
  ]);
  expect(fetchMock.mock.calls.every(([, init]) => init?.method === "GET")).toBe(true);
});

test("shows each judge's verdicts and names differences without counting or ranking", async () => {
  open();
  expect(cells(await row("Verdicts", /^Judge A/)).join()).toMatch(/^JUSTIFIED.*,JUSTIFIED/);
  const different = await row("Verdicts", /^Judge B/);
  expect(cells(different)[0]).toMatch(/^NOT JUSTIFIED/);
  expect(cells(different)[1]).toMatch(/^JUSTIFIED/);
  expect(different).toHaveTextContent("Different verdicts");
  expect(await row("Verdicts", /^Judge A/)).toHaveTextContent("Same verdict");
  expect(document.body).not.toHaveTextContent(/winner|majority|better model|score|\d of 3|overall/i);
});

test("shows every original text of both trials, exactly", async () => {
  open();
  await table("Summary");
  for (const trial of [storedTrial, laterTrial]) {
    for (const { output } of trial.roles) {
      for (const text of JSON.stringify(output).matchAll(/:"([^"]+)"/g)) {
        expect(screen.getAllByText(text[1]!, { exact: true }).length).toBeGreaterThan(0);
      }
    }
  }
});

test("switches between judges and between advocates with the keyboard", async () => {
  open();
  const first = await screen.findByRole("tab", { name: /Judge A/ });
  fireEvent.keyDown(first, { key: "ArrowRight" });
  const second = screen.getByRole("tab", { name: /Judge B/ });
  expect(second).toHaveFocus();
  expect(second).toHaveAttribute("aria-selected", "true");
  const panel = screen.getByRole("tabpanel", { name: /Judge B/ });
  expect(panel).toHaveTextContent("Principle of judge_b");
  expect(panel).toHaveTextContent("Another principle");
  expect(screen.getAllByRole("tab")).toHaveLength(7);
});

test("says that both trials had the same conditions if they had", async () => {
  open();
  const notes = await screen.findByRole("region", { name: "What limits this comparison" });
  expect(notes).toHaveTextContent(/same case, prompts, answer format and model settings/);
  expect(notes).toHaveTextContent(/doesn’t show that a model or a version is better/);
});

test.each([
  ["case", /different versions of the case/],
  ["prompts", /prompts were different/],
  ["output_format", /required form of the answers was different/],
  ["settings", /settings were different/],
] as const)("warns if the %s differs", async (part, warning) => {
  open(storedTrial, { ...laterTrial, versions: { ...storedTrial.versions, [part]: "other" } });
  const notes = await screen.findByRole("region", { name: "What limits this comparison" });
  expect(notes).toHaveTextContent(warning);
  expect(notes).not.toHaveTextContent(/same case, prompts/);
});

test("warns about what an older trial never recorded", async () => {
  open({ ...storedTrial, versions: { ...storedTrial.versions, prompts: null } });
  const notes = await screen.findByRole("region", { name: "What limits this comparison" });
  expect(notes).toHaveTextContent(/doesn’t say which prompts were used/);
});

const paid = (cost: Attempt["cost"], changes: Partial<Attempt> = {}): Attempt => ({
  number: 1,
  status: "succeeded",
  error: null,
  input_tokens: 1000,
  output_tokens: 300,
  reasoning_tokens: 120,
  cost,
  ...changes,
});
const reported = { usd: "0.002", status: "reported", ...foreseen } as const;
const live = (trial: StoredTrial, complete = true): StoredTrial => ({
  ...trial,
  simulated: false,
  identity: "verified",
  cost: { ...foreseen, known_usd: complete ? "0.014" : "0.012", complete },
  roles: trial.roles.map((role, index) => ({
    ...role,
    attempts: [
      complete || index > 0
        ? paid(reported)
        : paid(
            { ...reported, usd: null, status: "unknown" },
            { input_tokens: null, output_tokens: null, reasoning_tokens: null },
          ),
    ],
  })),
});

test("never shows an unknown cost or number of tokens as if it were known", async () => {
  open(live(storedTrial), live(laterTrial, false));
  expect(cells(await row("Summary", "Actual cost"))).toEqual([
    "$0.014",
    "At least $0.012. Some charges have not yet been confirmed.",
  ]);
  expect(cells(await row("Summary", "Tokens"))).toEqual([
    "7,000 read, 2,100 written (840 of them for reasoning)",
    "At least 6,000 read, 1,800 written (720 of them for reasoning)",
  ]);
  const notes = screen.getByRole("region", { name: "What limits this comparison" });
  expect(notes).toHaveTextContent(/cost of the later trial isn’t completely known/);
  expect(document.body).not.toHaveTextContent(/simulated/i);
});

test("shows no invented cost or tokens for simulated trials", async () => {
  open();
  expect(cells(await row("Summary", "Actual cost"))).toEqual([
    "Nothing was spent",
    "Nothing was spent",
  ]);
  expect(cells(await row("Summary", "Tokens"))).toEqual(["Not recorded", "Not recorded"]);
  expect(screen.getByText(/fake model wrote/)).toBeVisible();
});

test("shows second attempts and reused arguments, and where they came from", async () => {
  const grey = recoveredTrial.roles[3]!;
  const roles = laterTrial.roles.map((role) =>
    role.role_id === "grey_worm"
      ? { ...grey, recovered_from: { ...grey.recovered_from!, trial_id: trialId } }
      : role,
  ) as StoredTrial["roles"];
  open(storedTrial, { ...laterTrial, status: "completed_recovered", roles });
  expect(cells(await row("Summary", "Reused arguments"))).toEqual(["None", "Grey Worm"]);
  expect(cells(await row("Summary", "Second attempts"))).toEqual(["None", "Grey Worm"]);
  expect(screen.getByRole("region", { name: "What limits this comparison" })).toHaveTextContent(
    /later trial reused an argument, so not all of its results are fresh/,
  );
  fireEvent.click(screen.getByRole("tab", { name: /Grey Worm/ }));
  expect(screen.getByRole("tabpanel", { name: /Grey Worm/ })).toHaveTextContent(
    /reused from the earlier trial, so both texts are the same/,
  );
});

test("says when it isn't certain who gave the results", async () => {
  open(live(storedTrial), { ...live(laterTrial), identity: "unverified" });
  expect(cells(await row("Summary", "Source of the results"))).toEqual([
    "Confirmed",
    "Not confirmed",
  ]);
  expect(screen.getByRole("region", { name: "What limits this comparison" })).toHaveTextContent(
    /isn’t certain which models gave every result of the later trial/,
  );
});

test("keeps the technical details closed until asked for", async () => {
  open();
  const details = (await table("Records")).closest("details")!;
  expect(details).not.toHaveAttribute("open");
  expect(details).toHaveTextContent(laterId);
  expect(details).toHaveTextContent(storedTrial.snapshot_hash);
});

test.each([
  ["one trial twice", storedTrial, storedTrial, [trialId, trialId], /two different trials/],
  ["an unfinished trial", storedTrial, { ...laterTrial, status: "failed" }, undefined, /Only completed/],
  ["a live and a simulated trial", live(storedTrial), laterTrial, undefined, /simulated trial can’t be compared with a live one/],
  ["someone else's trial", storedTrial, 404, undefined, /can’t both be opened/],
] as const)("refuses to compare %s", async (_name, earlier, later, ids, reason) => {
  const failed = trialFixture.roles.map((role, index) =>
    index === 6 ? { ...role, status: "failed" as const, output: null } : role,
  ) as StoredTrial["roles"];
  const other =
    typeof later === "object" && later.status === "failed" ? { ...later, roles: failed } : later;
  open(earlier as StoredTrial, other as StoredTrial, ids as [string, string] | undefined);
  expect(await screen.findByRole("alert")).toHaveTextContent(reason);
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Your trials" })).toHaveAttribute("href", "/trials");
});

test("can be tried again after a lost connection, and reports an ended session", async () => {
  const { unmount } = open(storedTrial, 503);
  expect(await screen.findByRole("alert")).toHaveTextContent(/couldn’t be loaded/);
  expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();
  unmount();
  const { onEnd } = open(storedTrial, 401);
  await vi.waitFor(() => expect(onEnd).toHaveBeenCalled());
});

test("has no detectable accessibility violations", async () => {
  const { container } = open();
  await table("Summary");
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations).toEqual([]);
});

// Calls can be sent at other times without changing what anyone is asked (owner's testing, 29 Dec).
test("discloses another schedule without calling the questions different", async () => {
  const schedule = {
    ...laterTrial.schedule,
    busy_wait_seconds: 15,
    parallel_calls_by_model: { "synthetic/model-1": 1 },
  };
  open(storedTrial, { ...laterTrial, schedule });
  const notes = await screen.findByRole("region", { name: "What limits this comparison" });
  expect(notes).toHaveTextContent(/same case, prompts, answer format and model settings/);
  expect(notes).toHaveTextContent(
    /calls were sent on different schedules.*time.*not what anyone was asked/i,
  );
  expect(cells(await row("Records", "Calls at the same time"))).toEqual([
    "Up to 4",
    "Up to 4, but 1 for synthetic/model-1",
  ]);
  expect(cells(await row("Records", "Wait after a busy reply"))).toEqual([
    "30 seconds",
    "15 seconds",
  ]);
});

test("doesn’t mention schedules that are the same", async () => {
  open();
  const notes = await screen.findByRole("region", { name: "What limits this comparison" });
  expect(notes).not.toHaveTextContent(/schedule/i);
});
