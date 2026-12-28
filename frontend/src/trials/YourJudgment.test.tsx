import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { storedTrial } from "./fixture";
import type { HumanJudgment } from "./trials";
import { clearDrafts, YourJudgment } from "./YourJudgment";

const saved: HumanJudgment = {
  verdict: "UNDECIDED",
  reasoning: "Both sides\nhave a point.",
  created_at: "2026-12-28T11:00:00Z",
  updated_at: "2026-12-28T11:00:00Z",
};
const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const refuse = (status: number, code = "") => answer({ detail: { code } }, status);

function show(judgment: HumanJudgment | null = null) {
  return render(<YourJudgment trial={{ ...storedTrial, human_judgment: judgment }} />);
}
const choose = (name: string) => fireEvent.click(screen.getByRole("radio", { name }));
const write = (value: string) =>
  fireEvent.change(screen.getByLabelText(/^Your reasoning/), { target: { value } });
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

let request: ReturnType<typeof vi.fn>;
beforeEach(() => {
  clearDrafts();
  request = vi.fn(() => Promise.resolve(answer(saved)));
  vi.stubGlobal("fetch", request);
});

test("asks the question with three equal choices and selects none of them", async () => {
  const { container } = show();
  const section = screen.getByRole("region", { name: "Your judgment" });
  expect(section).toHaveTextContent("Was borrowing the kettle justified?");
  const choices = within(section).getAllByRole("radio");
  expect(choices.map((choice) => choice.closest("label")!.textContent)).toEqual([
    "JUSTIFIED",
    "NOT JUSTIFIED",
    "UNDECIDED",
  ]);
  for (const choice of choices) expect(choice).not.toBeChecked();
  expect(section).toHaveTextContent("Only you can see it");
  const { violations } = await axe.run(container, { rules: { region: { enabled: false } } });
  expect(violations).toEqual([]);
});

test("asks for a choice before it saves anything", () => {
  show();
  write("Not sure yet");
  click("Save judgment");
  expect(screen.getByRole("alert")).toHaveTextContent("Choose one of the three answers");
  expect(screen.getByRole("radio", { name: "JUSTIFIED" })).toHaveFocus();
  expect(request).not.toHaveBeenCalled();
});

test("saves the choice with its reasoning and shows what was saved", async () => {
  show();
  choose("UNDECIDED");
  write("Both sides\nhave a point.");
  click("Save judgment");
  await screen.findByText("Your judgment is saved.");
  const [path, options] = request.mock.calls[0]!;
  expect(path).toBe(`/api/trials/${storedTrial.id}/human-judgment`);
  expect(options.method).toBe("PUT");
  expect(JSON.parse(options.body)).toEqual({
    verdict: "UNDECIDED",
    reasoning: "Both sides\nhave a point.",
  });
  const section = screen.getByRole("region", { name: "Your judgment" });
  expect(section).toHaveTextContent("UNDECIDED");
  expect(section).toHaveTextContent("have a point.");
  expect(section).toHaveTextContent("Saved on 28 December 2026");
  expect(screen.queryByRole("radio")).toBeNull();
  expect(screen.getByRole("heading", { name: "Your judgment" })).toHaveFocus();
});

test("reasoning is optional", async () => {
  request.mockResolvedValue(answer({ ...saved, verdict: "JUSTIFIED", reasoning: null }));
  show();
  choose("JUSTIFIED");
  click("Save judgment");
  await screen.findByText("Your judgment is saved.");
  expect(JSON.parse(request.mock.calls[0]![1].body)).toEqual({
    verdict: "JUSTIFIED",
    reasoning: null,
  });
  expect(screen.getByText("You gave no reasoning.")).toBeVisible();
});

test("sends one request, however often the button is pressed", async () => {
  let finish = (_: Response) => {};
  request.mockReturnValue(new Promise<Response>((resolve) => (finish = resolve)));
  show();
  choose("UNDECIDED");
  click("Save judgment");
  click("Save judgment");
  expect(request).toHaveBeenCalledTimes(1);
  expect(screen.getByText("Saving your judgment…")).toBeVisible();
  finish(answer(saved));
  await screen.findByText("Your judgment is saved.");
});

test.each([
  ["the connection is lost", () => Promise.reject(new TypeError("lost")), "It may not have been saved"],
  ["storage is unavailable", () => Promise.resolve(refuse(503, "storage_unavailable")), "wasn’t saved"],
  ["the session has ended", () => Promise.resolve(refuse(401)), "Sign in again in another tab"],
])("keeps everything that was entered if %s", async (_, reply, text) => {
  request.mockImplementationOnce(reply);
  show();
  choose("NOT JUSTIFIED");
  write("My careful reasoning");
  click("Save judgment");
  expect(await screen.findByRole("alert")).toHaveTextContent(text);
  expect(screen.getByRole("radio", { name: "NOT JUSTIFIED" })).toBeChecked();
  expect(screen.getByLabelText(/^Your reasoning/)).toHaveValue("My careful reasoning");
  request.mockResolvedValue(answer({ ...saved, verdict: "NOT JUSTIFIED" }));
  click("Save judgment");
  await screen.findByText("Your judgment is saved.");
});

test("counts characters like the server and refuses a text that is too long", async () => {
  request.mockResolvedValue(refuse(503, "storage_unavailable"));
  show();
  choose("JUSTIFIED");
  write("⚖️".repeat(2500));
  click("Save judgment");
  expect(request).toHaveBeenCalledTimes(1);
  await screen.findByRole("alert");
  write("a".repeat(5001));
  click("Save judgment");
  expect(screen.getByText(/1 character too many/)).toBeVisible();
  expect(request).toHaveBeenCalledTimes(1);
});

test("a saved judgment can be edited, and canceling keeps the saved one", async () => {
  show(saved);
  expect(screen.queryByText("Your judgment is saved.")).toBeNull();
  click("Edit judgment");
  expect(screen.getByRole("radio", { name: "UNDECIDED" })).toBeChecked();
  expect(screen.getByLabelText(/^Your reasoning/)).toHaveValue(saved.reasoning);
  choose("JUSTIFIED");
  write("Changed");
  click("Cancel");
  expect(request).not.toHaveBeenCalled();
  expect(screen.getByRole("region", { name: "Your judgment" })).toHaveTextContent("UNDECIDED");
  click("Edit judgment");
  expect(screen.getByRole("radio", { name: "UNDECIDED" })).toBeChecked();
  choose("JUSTIFIED");
  request.mockResolvedValue(
    answer({ ...saved, verdict: "JUSTIFIED", updated_at: "2026-12-28T12:30:00Z" }),
  );
  click("Save judgment");
  await screen.findByText("Your judgment is saved.");
  expect(screen.getByRole("region", { name: "Your judgment" })).toHaveTextContent(
    /Saved on 28 December 2026.*Last changed on 28 December 2026/,
  );
});

test("skipping saves nothing, differs from UNDECIDED and can be undone", () => {
  show();
  click("Skip for now");
  const section = screen.getByRole("region", { name: "Your judgment" });
  expect(section).toHaveTextContent("You skipped this. Nothing was saved.");
  expect(section).not.toHaveTextContent("UNDECIDED");
  expect(request).not.toHaveBeenCalled();
  click("Give your judgment");
  for (const choice of screen.getAllByRole("radio")) expect(choice).not.toBeChecked();
});

test("unsaved input survives leaving the page and asks before the tab closes", async () => {
  const { unmount } = show();
  const leave = () => {
    const event = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(event);
    return event.defaultPrevented;
  };
  expect(leave()).toBe(false);
  choose("JUSTIFIED");
  write("Half a thought");
  expect(leave()).toBe(true);
  unmount();
  show();
  expect(screen.getByRole("radio", { name: "JUSTIFIED" })).toBeChecked();
  expect(screen.getByLabelText(/^Your reasoning/)).toHaveValue("Half a thought");
  request.mockResolvedValue(answer({ ...saved, verdict: "JUSTIFIED" }));
  click("Save judgment");
  await waitFor(() => expect(leave()).toBe(false));
});

test("a trial without all verdicts can't be judged", () => {
  render(<YourJudgment trial={{ ...storedTrial, status: "failed" }} />);
  expect(screen.queryByRole("radio")).toBeNull();
  expect(screen.getByText(/needs three verdicts/)).toBeVisible();
});
