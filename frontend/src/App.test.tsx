// FR-17 (part), NFR-05: the shell reports real service health in every state.
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { App } from "./App";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status });
const healthy = () => json({ status: "ok", service: "tribunal" });

function stubFetch(...replies: Array<() => Promise<Response>>) {
  const fetchMock = vi.fn<typeof fetch>();
  replies.forEach((reply) => fetchMock.mockImplementationOnce(reply));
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
  expect(fetchMock).toHaveBeenCalledTimes(2);
});
