// FR-17 (part), NFR-05: the shell reports real service health in every state.
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";
import { caseFixture } from "./case/fixture";
import { trialFixture } from "./results/fixture";
import { entry, storedTrial, trialId } from "./trials/fixture";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const healthy = () => json({ status: "ok", service: "tribunal" });

const models = [1, 2, 3, 4, 5, 6, 7].map((n) => ({
  id: `synthetic/${n}`,
  label: `Model ${n}`,
  problem: null,
}));

const signedOut = { status: "signed_out", reviewer: null, expires_at: null };
const signedIn = {
  status: "signed_in",
  reviewer: { label: "First reviewer", role: "reviewer" },
  expires_at: "2026-12-28T22:00:00Z",
};
let session: unknown;
beforeEach(() => {
  session = signedOut;
  window.history.replaceState(null, "", "/");
});

function stubFetch(...replies: Array<() => Promise<Response>>) {
  const fetchMock = vi.fn<typeof fetch>();
  const queue = [...replies];
  fetchMock.mockImplementation(async (url, init) => {
    if (url === "/api/session") {
      if (init?.method === "DELETE") return new Response(null, { status: 204 });
      return json(init?.method === "POST" ? signedIn : session);
    }
    if (url === "/api/trials") return json({ trials: [entry], next: null });
    if (url === `/api/trials/${trialId}`) return json(storedTrial);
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
  expect(await screen.findByText(/^Service is running/)).toBeInTheDocument();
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
  expect(screen.queryByText(/^Service is running/)).not.toBeInTheDocument();
});

test("recovers when the user retries", async () => {
  const fetchMock = stubFetch(
    async () => json({}, 500),
    async () => healthy(),
  );
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
  expect(await screen.findByText(/^Service is running/)).toBeInTheDocument();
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
  ["healthy", async () => healthy(), /^Service is running/],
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
  session = signedIn;
  render(<App />);
  const button = await screen.findByRole("button", { name: "Try again" });
  expect(fetchMock.mock.calls.some(([url]) => url === "/api/case")).toBe(false);
  fireEvent.click(button);
  expect(await screen.findByRole("heading", { name: "The missing kettle" })).toBeInTheDocument();
});

test("has no detectable accessibility violations with sign-in and sample results", async () => {
  stubFetch(async () => healthy());
  const { container } = render(<App />);
  await screen.findByLabelText("Access code");
  fireEvent.click(await screen.findByRole("button", { name: "Show sample results" }));
  await screen.findByRole("region", { name: "Sample results" });
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations.map((violation) => violation.id)).toEqual([]);
});

// Reviewers and pages (FR-12, FR-19, NFR-05; AC-17, AC-26)

const urls = (fetchMock: ReturnType<typeof stubFetch>) =>
  fetchMock.mock.calls.map(([url]) => String(url));

test("offers samples and sign-in to visitors, without asking for the case", async () => {
  const fetchMock = stubFetch(async () => healthy());
  render(<App />);
  expect(await screen.findByLabelText("Access code")).toBeVisible();
  expect(await screen.findByRole("button", { name: "Show sample results" })).toBeEnabled();
  expect(urls(fetchMock)).not.toContain("/api/case");
  expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
});

test("shows the case after signing in and removes it after signing out", async () => {
  stubFetch(async () => healthy());
  render(<App />);
  fireEvent.change(await screen.findByLabelText("Access code"), { target: { value: "CODE" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("heading", { name: "The missing kettle" })).toBeVisible();
  expect(screen.getByRole("banner")).toHaveTextContent("Signed in as First reviewer");
  expect(screen.queryByLabelText("Access code")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(await screen.findByLabelText("Access code")).toBeVisible();
  expect(screen.getByText("You’ve signed out.")).toBeVisible();
  expect(screen.queryByText("The missing kettle")).not.toBeInTheDocument();
});

test("does not claim a sign-out that failed", async () => {
  session = signedIn;
  const fetchMock = stubFetch(async () => healthy());
  render(<App />);
  const button = await screen.findByRole("button", { name: "Sign out" });
  fetchMock.mockImplementationOnce(async () => json({}, 503));
  fireEvent.click(button);
  expect(await screen.findByText(/still signed in/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Sign out" })).toBeVisible();
});

test("explains an expired session and returns to the same page after signing in", async () => {
  session = signedIn;
  window.history.replaceState(null, "", `/trials/${trialId}`);
  const fetchMock = stubFetch(async () => healthy());
  const usual = fetchMock.getMockImplementation()!;
  let expired = true;
  fetchMock.mockImplementation(async (url, init) =>
    expired && String(url).startsWith("/api/trials/")
      ? json({ detail: { code: "session_ended" } }, 401)
      : usual(url, init),
  );
  render(<App />);
  expect(await screen.findByText(/session has ended/)).toBeVisible();
  expired = false;
  fireEvent.change(screen.getByLabelText("Access code"), { target: { value: "CODE" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByText(/^Trial complete/)).toBeVisible();
  expect(window.location.pathname).toBe(`/trials/${trialId}`);
});

test("moves between pages, updates the title and focuses each page's heading", async () => {
  session = signedIn;
  stubFetch(async () => healthy());
  render(<App />);
  fireEvent.click(await screen.findByRole("link", { name: "Your trials" }));
  const heading = await screen.findByRole("heading", { level: 2, name: "Your trials" });
  expect(heading).toHaveFocus();
  expect(window.location.pathname).toBe("/trials");
  expect(document.title).toBe("Your trials – Tribunal");
  expect(screen.getByRole("link", { name: "Your trials" })).toHaveAttribute("aria-current", "page");

  fireEvent.click(await screen.findByRole("link", { name: /^View trial/ }));
  expect(await screen.findByText(/^Trial complete/)).toBeVisible();
  expect(window.location.pathname).toBe(`/trials/${trialId}`);

  act(() => {
    window.history.replaceState(null, "", "/");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  expect(await screen.findByRole("heading", { name: "The missing kettle" })).toBeVisible();
  expect(document.title).toBe("Case briefing – Tribunal");
});

test.each(["/trials", `/trials/${trialId}`])("asks visitors at %s to sign in first", async (path) => {
  window.history.replaceState(null, "", path);
  const fetchMock = stubFetch(async () => healthy());
  render(<App />);
  expect(await screen.findByLabelText("Access code")).toBeVisible();
  expect(urls(fetchMock).filter((url) => url.startsWith("/api/trials"))).toEqual([]);
});

test("explains why nobody can sign in when storage is unavailable", async () => {
  session = { status: "unavailable", reviewer: null, expires_at: null };
  stubFetch(async () => healthy());
  render(<App />);
  expect(await screen.findByText(/Sign-in isn’t available on this server/)).toBeVisible();
  expect(screen.queryByLabelText("Access code")).not.toBeInTheDocument();
  expect(await screen.findByRole("button", { name: "Show sample results" })).toBeEnabled();
});

test("says when a page doesn't exist", async () => {
  window.history.replaceState(null, "", "/nowhere");
  stubFetch(async () => healthy());
  render(<App />);
  expect(await screen.findByRole("heading", { level: 2, name: "Page not found" })).toBeVisible();
});

test("has no detectable accessibility violations for a signed-in reviewer", async () => {
  session = signedIn;
  stubFetch(async () => healthy());
  const { container } = render(<App />);
  await screen.findByRole("heading", { name: "The missing kettle" });
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations.map((violation) => violation.id)).toEqual([]);
});

// Turn 9: three destinations, each with its own address.
test.each([
  ["/", "Case briefing", "The missing kettle"],
  ["/new-trial", "New trial", "Configure a trial"],
  ["/trials", "Your trials", "Your trials"],
])("opens %s directly and marks %s as the current page", async (path, name, heading) => {
  session = signedIn;
  window.history.replaceState(null, "", path);
  stubFetch(async () => healthy());
  render(<App />);
  expect(await screen.findByRole("heading", { level: 2, name: heading })).toBeVisible();
  const pages = screen.getByRole("navigation", { name: "Pages" });
  const links = within(pages).getAllByRole("link");
  expect(links.map((link) => link.textContent)).toEqual([
    "Case briefing",
    "New trial",
    "Your trials",
  ]);
  const current = links.filter((link) => link.hasAttribute("aria-current"));
  expect(current.map((link) => link.textContent)).toEqual([name]);
  expect(document.title).toBe(`${name} – Tribunal`);
});

test("goes from the briefing to a new trial, and back", async () => {
  session = signedIn;
  stubFetch(async () => healthy());
  render(<App />);
  fireEvent.click(await screen.findByRole("link", { name: "Configure a trial" }));
  const heading = await screen.findByRole("heading", { level: 2, name: "Configure a trial" });
  expect(heading).toHaveFocus();
  expect(window.location.pathname).toBe("/new-trial");
  act(() => window.history.back());
  expect(await screen.findByRole("heading", { name: "The missing kettle" })).toBeVisible();
});

test("shows the illustrated opening to visitors only", async () => {
  stubFetch(async () => healthy());
  const { container, unmount } = render(<App />);
  await screen.findByLabelText("Access code");
  expect(container.querySelector(".arches")).toBeInTheDocument();
  unmount();
  session = signedIn;
  stubFetch(async () => healthy());
  const second = render(<App />);
  await screen.findByRole("button", { name: "Sign out" });
  expect(second.container.querySelector(".arches")).toBeNull();
});

test("offers a way past the navigation", async () => {
  session = signedIn;
  stubFetch(async () => healthy());
  render(<App />);
  await screen.findByRole("button", { name: "Sign out" });
  fireEvent.click(screen.getByRole("link", { name: "Skip to the content" }));
  expect(screen.getByRole("main")).toHaveFocus();
});

// FR-14, NFR-05: the comparison has an address of its own, and belongs to the history.
test("opens a comparison by its address, under the reviewer's trials", async () => {
  session = signedIn;
  window.history.replaceState(null, "", `/trials/compare/${trialId}/${trialId}`);
  stubFetch(async () => healthy());
  render(<App />);
  expect(await screen.findByRole("heading", { name: "Compare two trials" })).toBeVisible();
  expect(document.title).toBe("Compare two trials – Tribunal");
  expect(screen.getByRole("link", { name: "Your trials", current: true })).toBeVisible();
});
