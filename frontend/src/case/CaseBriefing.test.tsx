// FR-01, AC-01, NFR-05: the briefing shows the whole case or explains why it cannot.
import { fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { expect, test, vi } from "vitest";
import { CaseBriefing } from "./CaseBriefing";
import { caseFixture } from "./fixture";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const unavailable = (code: string) => json({ detail: { code, message: "server text" } }, 503);

function stubFetch(...replies: Array<() => Promise<Response>>) {
  const fetchMock = vi.fn<typeof fetch>();
  replies.forEach((reply) => fetchMock.mockImplementationOnce(reply));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

async function renderLoaded() {
  const fetchMock = stubFetch(async () => json(caseFixture));
  const view = render(<CaseBriefing />);
  await screen.findByRole("heading", { level: 2, name: "The missing kettle" });
  return { ...view, fetchMock };
}

test("shows a loading state first", () => {
  stubFetch(() => new Promise(() => {}));
  render(<CaseBriefing />);
  expect(screen.getByRole("status")).toHaveTextContent("Loading the case");
});

test("shows the question, record, facts, open questions and evidence limits", async () => {
  const { fetchMock } = await renderLoaded();
  expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/case");
  expect(screen.getByText("Was the kettle moved?")).toBeVisible();
  expect(screen.getByRole("cell", { name: "Nobody" })).toBeVisible();
  expect(screen.getByRole("heading", { level: 3, name: "Agreed factual record" })).toBeVisible();
  expect(screen.getByText("Who saw it?")).toBeVisible();
  expect(screen.getByText("Rumors.")).toBeVisible();
});

test("shows case wording as text, never as markup", async () => {
  await renderLoaded();
  expect(screen.getByText("The kettle was <b>warm</b>.")).toBeVisible();
});

test("groups advocates by side and gives every participant the same structure", async () => {
  await renderLoaded();
  const defence = screen.getByRole("region", { name: "Defence" });
  const prosecution = screen.getByRole("region", { name: "Prosecution" });
  expect(within(defence).getAllByRole("article")).toHaveLength(2);
  expect(within(prosecution).getAllByRole("article")).toHaveLength(2);
  expect(screen.getAllByRole("article")).toHaveLength(7);
  for (const article of screen.getAllByRole("article")) {
    expect(article.className).toBe(screen.getAllByRole("article")[0]?.className);
  }
});

test("shows each opening and expands the full profile on request", async () => {
  await renderLoaded();
  expect(screen.getByText("Judge two opening")).toBeVisible();
  expect(screen.getByText("Judge two concession")).not.toBeVisible();
  fireEvent.click(screen.getByText("Full profile of Judge two"));
  expect(screen.getByText("Judge two concession")).toBeVisible();
});

test("identifies the case version", async () => {
  await renderLoaded();
  expect(screen.getByText(/SYNTHETIC-1/)).toHaveTextContent("abcdef012345");
});

test.each([
  ["missing", async () => unavailable("case_assets_missing"), "aren’t installed"],
  ["altered", async () => unavailable("case_assets_invalid"), "don’t match the approved version"],
  ["unreachable", async () => Promise.reject(new TypeError("offline")), "couldn’t be loaded"],
  ["malformed", async () => json({ case_id: "SYNTHETIC-1" }), "couldn’t be loaded"],
  [
    "incomplete",
    async () => json({ ...caseFixture, profiles: caseFixture.profiles.slice(1) }),
    "couldn’t be loaded",
  ],
])("explains when the case is %s and shows no case content", async (_state, reply, message) => {
  stubFetch(reply);
  render(<CaseBriefing />);
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(screen.queryByRole("article")).not.toBeInTheDocument();
});

test("recovers when the user retries", async () => {
  stubFetch(
    async () => unavailable("case_assets_missing"),
    async () => json(caseFixture),
  );
  render(<CaseBriefing />);
  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Was the kettle moved?")).toBeVisible();
});

test("has no detectable accessibility violations when loaded", async () => {
  const { container } = await renderLoaded();
  container.querySelectorAll("details").forEach((details) => (details.open = true));
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations).toEqual([]);
});
