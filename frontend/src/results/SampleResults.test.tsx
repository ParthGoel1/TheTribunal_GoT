// FR-09, FR-11 (part), AC-10 (part): seven separate results, clearly labeled as samples.
import { render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { expect, test } from "vitest";
import { trialFixture } from "./fixture";
import { SampleResults } from "./SampleResults";

const card = (name: string) => screen.getByRole("article", { name, hidden: true });
const seat = (name: string) => screen.getByRole("region", { name });
const strings = (value: unknown): string[] =>
  typeof value === "object" && value !== null
    ? Object.values(value).flatMap(strings)
    : [String(value)];

test("says plainly that no AI produced the results", () => {
  render(<SampleResults trial={trialFixture} />);
  const region = screen.getByRole("region", { name: "Sample results" });
  expect(region).toHaveTextContent(/placeholder text about an invented case/);
  expect(region).toHaveTextContent(/No AI was used/);
});

test("marks every participant's card as a sample", () => {
  render(<SampleResults trial={trialFixture} />);
  const cards = screen.getAllByRole("article", { hidden: true });
  expect(cards).toHaveLength(7);
  for (const each of cards) expect(within(each).getByText("Sample")).toBeInTheDocument();
  for (const name of ["Judge A", "Judge B", "Judge C"]) {
    expect(within(seat(name)).getByText("Sample")).toBeVisible();
  }
});

test("shows three separate verdicts with the same styling", () => {
  render(<SampleResults trial={trialFixture} />);
  const verdicts = ["Judge A", "Judge B", "Judge C"].map((name) =>
    within(seat(name)).getByText(/^(NOT )?JUSTIFIED$/),
  );
  expect(verdicts.map((verdict) => verdict.textContent)).toEqual([
    "JUSTIFIED",
    "NOT JUSTIFIED",
    "JUSTIFIED",
  ]);
  expect(new Set(verdicts.map((verdict) => verdict.className)).size).toBe(1);
});

test("offers no tally, majority or combined verdict", () => {
  render(<SampleResults trial={trialFixture} />);
  const region = screen.getByRole("region", { name: "Sample results" });
  expect(region).toHaveTextContent(/doesn’t combine them/);
  expect(region).not.toHaveTextContent(/majority|unanimous|overall|2 of 3|(^|\s)2–1|two to one/i);
  // Each verdict appears with its judge only: on the seat, on the tab and above the reasoning.
  for (const name of ["Judge A", "Judge B", "Judge C"]) {
    expect(within(seat(name)).getAllByText(/JUSTIFIED/)).toHaveLength(1);
    expect(within(card(name)).getAllByText(/JUSTIFIED/)).toHaveLength(1);
    expect(screen.getByRole("tab", { name: new RegExp(name) })).toHaveTextContent(/JUSTIFIED$/);
  }
  expect(within(region).getAllByText(/JUSTIFIED/)).toHaveLength(9);
});

test.each(trialFixture.roles.map((role) => [role.role_id, role] as const))(
  "shows the complete output and model of %s",
  (_id, role) => {
    render(<SampleResults trial={trialFixture} />);
    const region = screen.getByRole("region", { name: "Sample results" });
    for (const text of [...strings(role.output), role.model]) {
      expect(region).toHaveTextContent(text);
    }
  },
);

test("names the side of every advocate", () => {
  render(<SampleResults trial={trialFixture} />);
  const tabs = within(screen.getByRole("tablist", { name: "Advocates" })).getAllByRole("tab");
  expect(tabs.map((tab) => tab.textContent)).toEqual([
    "DefenceJon Snow",
    "DefenceTyrion Lannister",
    "ProsecutionDaenerys Targaryen",
    "ProsecutionGrey Worm",
  ]);
  expect(card("Grey Worm")).toHaveTextContent("Advocate for the prosecution");
});

test("shows model text as text, never as markup", () => {
  const [first, ...rest] = trialFixture.roles;
  if (first?.kind !== "advocate" || !first.output) throw new Error("Unexpected fixture");
  const attack = '<img src=x onerror="alert(1)"><b>bold</b>';
  const trial = {
    ...trialFixture,
    roles: [{ ...first, output: { ...first.output, closing: attack } }, ...rest],
  };
  const { container } = render(<SampleResults trial={trial} />);
  expect(screen.getByText(attack)).toBeVisible();
  expect(container.querySelector("img, b")).toBeNull();
});

test("moves focus to the results when they appear", () => {
  render(<SampleResults trial={trialFixture} />);
  expect(screen.getByRole("region", { name: "Sample results" })).toHaveFocus();
});

test("has no detectable accessibility violations", async () => {
  const { container } = render(<SampleResults trial={trialFixture} />);
  expect(screen.getAllByRole("article", { hidden: true })).toHaveLength(7);
  const { violations } = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  expect(violations).toEqual([]);
});
