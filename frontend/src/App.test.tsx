// FR-17 (part), NFR-05: the shell reports real service health in every state.
import { fireEvent, render, screen } from "@testing-library/react";
import axe from "axe-core";
import { expect, test, vi } from "vitest";
import { App } from "./App";
import { caseFixture } from "./case/fixture";
import { trialFixture } from "./results/fixture";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const healthy = () => json({ status: "ok", service: "tribunal" });

const models = [1, 2, 3, 4, 5, 6, 7].map((n) => ({ id: `synthetic/${n}`, label: `Model ${n}` }));

function stubFetch(...replies: Array<() => Promise<Response>>) {
  const fetchMock = vi.fn<typeof fetch>();
  const queue = [...replies];
  fetchMock.mockImplementation(async (url) => {
    if (url === "/api/storage") return json({ status: "not_configured" });
    if (url === "/api/case") return json(caseFixture);
    if (url === "/api/models") return json({ version: "t", synthetic: true, models });
    if (url === "/api/sample-trials") return json({ sample: true, trial: trialFixture });
    const reply = queue.shift();
    if (!reply) throw new Error("Unexpected request");
    return reply();
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

test("shows a loading state while health is being checked", () => {
  stubFetch(() => new Promise(() => {}));
  render(<App />);
  expect(screen.getByRole("status")).toHaveTextContent("Checking service");
});

test("shows the healthy state after a valid response", async () => {
  const fetchMock = stubFetch(async () => healthy());
  render(<App />);
  expect(await screen.findByText("Service is running")).toBeInTheDocument();
  expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/health");
});

test.each([
  ["the network fails", async () => Promise.reject(new TypeError("offline"))],
  ["the server returns an error", async () => json({ status: "ok" }, 503)],
  ["the body is not JSON", async () => new Response("<html></html>")],
  ["the body is not a health report", async () => json({ status: "down" })],
])("shows an error when %s", async (_case, reply) => {
  stubFetch(reply);
  render(<App />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Service is unavailable");
  expect(screen.queryByText("Service is running")).not.toBeInTheDocument();
});

test("recovers when the user retries", async () => {
  const fetchMock = stubFetch(
    async () => json({}, 500),
    async () => healthy(),
  );
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Service is running")).toBeInTheDocument();
  const healthCalls = fetchMock.mock.calls.filter(([url]) => url === "/api/health");
  expect(healthCalls).toHaveLength(2);
});

test("states that the final judgment belongs to the person", () => {
  stubFetch(() => new Promise(() => {}));
  render(<App />);
  expect(screen.getByRole("heading", { level: 1, name: "Tribunal" })).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { level: 2, name: "The final judgment is yours" }),
  ).toBeInTheDocument();
});

test("keeps keyboard focus in the service panel after a retry", async () => {
  stubFetch(
    async () => json({}, 500),
    () => new Promise(() => {}),
  );
  render(<App />);
  const button = await screen.findByRole("button", { name: "Try again" });
  button.focus();
  fireEvent.click(button);
  expect(screen.getByRole("region", { name: "Service status" })).toHaveFocus();
});

test.each([
  ["loading", () => new Promise<Response>(() => {}), "Checking service…"],
  ["healthy", async () => healthy(), "Service is running"],
  ["error", async () => json({}, 500), /Service is unavailable/],
])("has no detectable accessibility violations when %s", async (_state, reply, text) => {
  stubFetch(reply);
  const { container } = render(<App />);
  await screen.findByText(text);
  // jsdom has no layout or canvas, so contrast is checked in tokens.test.ts and in a browser.
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations).toEqual([]);
});

test("credits the bundled fonts and links to their licenses", () => {
  stubFetch(() => new Promise(() => {}));
  render(<App />);
  const footer = screen.getByRole("contentinfo");
  expect(footer).toHaveTextContent("Alegreya and Alegreya Sans");
  expect(screen.getByRole("link", { name: "Third-party licenses" })).toHaveAttribute(
    "href",
    "/licenses/third-party.txt",
  );
});

test("shows the case only after the service is healthy", async () => {
  const fetchMock = stubFetch(
    async () => json({}, 500),
    async () => healthy(),
  );
  render(<App />);
  const button = await screen.findByRole("button", { name: "Try again" });
  expect(fetchMock.mock.calls.some(([url]) => url === "/api/case")).toBe(false);
  fireEvent.click(button);
  expect(await screen.findByRole("heading", { name: "The missing kettle" })).toBeInTheDocument();
});

test("has no detectable accessibility violations with the case and sample results", async () => {
  stubFetch(async () => healthy());
  const { container } = render(<App />);
  await screen.findByRole("heading", { name: "The missing kettle" });
  fireEvent.click(await screen.findByRole("button", { name: "Show sample results" }));
  await screen.findByRole("region", { name: "Sample results" });
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations.map((violation) => violation.id)).toEqual([]);
});
