// FR-19, NFR-02, NFR-05; AC-17, AC-26: signing in with an access code.
import { fireEvent, render, screen } from "@testing-library/react";
import axe from "axe-core";
import { expect, test, vi } from "vitest";
import { SignIn } from "./SignIn";

const json = (body: unknown, status = 200, headers = {}) =>
  new Response(JSON.stringify(body), { status, headers });
const session = {
  status: "signed_in",
  reviewer: { label: "First reviewer", role: "reviewer" },
  expires_at: "2026-12-28T22:00:00Z",
};
const refusal = (code: string, status: number, headers = {}) => async () =>
  json({ detail: { code } }, status, headers);

function open(reply: () => Promise<Response>) {
  const fetchMock = vi.fn<typeof fetch>(reply);
  vi.stubGlobal("fetch", fetchMock);
  const onSignedIn = vi.fn();
  return { ...render(<SignIn onSignedIn={onSignedIn} />), fetchMock, onSignedIn };
}
const field = () => screen.getByLabelText<HTMLInputElement>("Access code");
const submit = (code: string) => {
  fireEvent.change(field(), { target: { value: code } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
};

test("sends the code once, in the request body, and reports the session", async () => {
  const { fetchMock, onSignedIn } = open(async () => json(session));
  submit("ABC-DEF");
  await vi.waitFor(() => expect(onSignedIn).toHaveBeenCalledWith(session));
  expect(fetchMock).toHaveBeenCalledTimes(1);
  const [url, init] = fetchMock.mock.calls[0]!;
  expect([url, init?.method, init?.body]).toEqual([
    "/api/session",
    "POST",
    JSON.stringify({ code: "ABC-DEF" }),
  ]);
});

test("asks for a code before sending anything", () => {
  const { fetchMock } = open(async () => json(session));
  submit("  ");
  expect(fetchMock).not.toHaveBeenCalled();
  expect(field()).toBeInvalid();
  expect(field()).toHaveFocus();
  expect(field()).toHaveAccessibleDescription(/Enter your access code/);
});

test.each([
  ["a wrong code", refusal("code_rejected", 401), /code isn’t valid/],
  ["too many attempts", refusal("too_many_attempts", 429, { "Retry-After": "840" }), /14 minutes/],
  ["unavailable storage", refusal("storage_unavailable", 503), /sign-in isn’t available/i],
  ["a lost connection", async () => Promise.reject(new TypeError()), /Check your connection/],
  ["a strange reply", async () => json({ status: "signed_out" }), /Check your connection/],
])("explains %s and keeps the reviewer signed out", async (_name, reply, message) => {
  const { onSignedIn } = open(reply);
  submit("ABC");
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(onSignedIn).not.toHaveBeenCalled();
  expect(field()).toHaveFocus();
});

test("never shows the code as plain text", () => {
  open(async () => json(session));
  expect(field()).toHaveAttribute("type", "password");
});

test("has no detectable accessibility violations, including with an error", async () => {
  const { container } = open(refusal("code_rejected", 401));
  submit("ABC");
  await screen.findByRole("alert");
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations).toEqual([]);
});
