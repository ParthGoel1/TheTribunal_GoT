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
  expect(screen.getAllByText("Was the kettle moved?")).toHaveLength(1);
  expect(screen.getByText("Defendant").parentElement).toHaveTextContent("Nobody");
  expect(screen.getByRole("link", { name: "Configure a trial" })).toHaveAttribute(
    "href",
    "/new-trial",
  );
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

test("shows each opening, and the full profile in a drawer on request", async () => {
  await renderLoaded();
  expect(screen.getByText("Judge two opening")).toBeVisible();
  expect(screen.queryByText("Judge two concession")).toBeNull();
  const opener = screen.getByRole("button", { name: "Full profile of Judge two" });
  opener.focus();
  fireEvent.click(opener);
  const drawer = screen.getByRole("dialog", { name: "Judge two" });
  expect(within(drawer).getByText("Judge two opening")).toBeVisible();
  expect(within(drawer).getByText("Judge two concession")).toBeVisible();
  fireEvent.click(within(drawer).getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(opener).toHaveFocus();
});

test("links to every part of the case and moves the focus there", async () => {
  await renderLoaded();
  const parts = screen.getByRole("navigation", { name: "Parts of the case" });
  expect(within(parts).getAllByRole("link").map((link) => link.textContent)).toEqual([
    "Overview",
    "Agreed facts",
    "Open questions",
    "Evidence rules",
    "Participants",
  ]);
  for (const link of within(parts).getAllByRole("link")) {
    expect(document.querySelector(link.getAttribute("href")!)).toBeInTheDocument();
  }
  fireEvent.click(within(parts).getByRole("link", { name: "Open questions" }));
  expect(screen.getByRole("heading", { name: "Open questions" })).toHaveFocus();
});

test("numbers the facts and sets off the category of a question without changing a word", async () => {
  const [record, facts, , ...rest] = caseFixture.charge_sheet.sections;
  const questions = { ...facts!, heading: "Open questions", items: ["Heat: Was it hot?"] };
  const charge_sheet = {
    ...caseFixture.charge_sheet,
    sections: [record!, facts!, questions, ...rest],
  };
  stubFetch(async () => json({ ...caseFixture, charge_sheet }));
  render(<CaseBriefing />);
  const fact = await screen.findByText("The kettle was <b>warm</b>.");
  expect(fact.closest("ol")).toBeInTheDocument();
  expect(screen.getByText("Heat:").closest("li")).toHaveTextContent(/^Heat: Was it hot\?$/);
});

test("identifies the case version", async () => {
  await renderLoaded();
  const details = screen.getByText("Version details").closest("details");
  expect(details).toHaveTextContent("SYNTHETIC-1");
  expect(details).toHaveTextContent(caseFixture.snapshot_hash);
  expect(details).not.toHaveAttribute("open");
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

const paragraphs = ["Kettles matter in this <b>invented</b> land.", "Nobody owns one."];

test("offers a background that is closed at first and marked as no evidence", async () => {
  stubFetch(async () => json({ ...caseFixture, background: paragraphs }));
  render(<CaseBriefing />);
  const summary = await screen.findByText("New to Game of Thrones?");
  const background = summary.closest("details")!;
  expect(summary.tagName).toBe("SUMMARY");
  expect(background).not.toHaveAttribute("open");
  fireEvent.click(summary);
  expect(background).toHaveAttribute("open");
  for (const paragraph of paragraphs) expect(within(background).getByText(paragraph)).toBeVisible();
  expect(background).toHaveTextContent(/isn’t evidence.*participants never see it/);
  // The label comes before the text, so nobody reads the text as part of the record.
  const label = within(background).getByText(/isn’t evidence/);
  const first = within(background).getByText(paragraphs[0]!);
  expect(label.compareDocumentPosition(first)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  // Near the beginning, and outside the official record.
  const record = screen.getByRole("heading", { level: 3, name: "Case overview" });
  expect(background.compareDocumentPosition(record)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  expect(background.closest(".case-record")).toBeNull();
});

test.each([undefined, null, []])("leaves the background out if there is none (%s)", async (background) => {
  stubFetch(async () => json({ ...caseFixture, background }));
  render(<CaseBriefing />);
  await screen.findByRole("heading", { level: 2, name: "The missing kettle" });
  expect(screen.queryByText("New to Game of Thrones?")).toBeNull();
});
