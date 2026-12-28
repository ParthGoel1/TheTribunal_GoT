// NFR-01, NFR-05: people can tell why trials can't be saved, and aren't bothered while they can.
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { hasStorageProblem, storageNote, StorageProblem, useStorage } from "./StorageStatus";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

function stubStorage(...replies: Array<() => Promise<Response>>) {
  const fetchMock = vi.fn<typeof fetch>();
  replies.forEach((reply) => fetchMock.mockImplementationOnce(reply));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function Storage() {
  const { state, retry } = useStorage();
  return (
    <>
      <p>Note: {storageNote(state)}</p>
      {hasStorageProblem(state) && <StorageProblem state={state} retry={retry} />}
    </>
  );
}

test("says when trials can be saved", async () => {
  const fetchMock = stubStorage(async () => json({ status: "ready" }));
  render(<Storage />);
  expect(await screen.findByText("Note: Trial storage is ready.")).toBeVisible();
  expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/storage");
});

test("explains a missing database without raising an alarm", async () => {
  stubStorage(async () => json({ status: "not_configured" }));
  render(<Storage />);
  expect(await screen.findByText(/can’t be saved on this server yet/)).toBeVisible();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("asks for setup to be finished when the database isn't migrated", async () => {
  stubStorage(async () => json({ status: "needs_migration" }));
  render(<Storage />);
  expect(await screen.findByRole("alert")).toHaveTextContent("database setup isn’t finished");
});

test.each([
  ["the database is down", async () => json({ status: "unavailable" })],
  ["the request fails", async () => json({}, 500)],
  ["the reply is not understood", async () => json({ status: "excellent" })],
])("offers a retry when %s", async (_case, reply) => {
  stubStorage(reply, async () => json({ status: "ready" }));
  render(<Storage />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Trial storage is unavailable");
  fireEvent.click(screen.getByRole("button", { name: "Check storage again" }));
  expect(await screen.findByText("Note: Trial storage is ready.")).toBeVisible();
});
