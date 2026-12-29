// FR-11, NFR-03, DEC-91: short costs in summaries, exact ones in the details.
import { expect, test } from "vitest";
import { formatCost, formatExactCost, formatRoughly } from "./format";

const cost = (known_usd: string, complete = true) => ({ known_usd, complete });

test.each([
  ["0.00423817", "$0.0042"],
  ["0.02000000", "$0.02"],
  ["1.23456789", "$1.2346"],
  ["0.00009999", "Less than $0.0001"],
  ["0.00000001", "Less than $0.0001"],
  ["0.00000000", "$0.00"],
])("shortens a known cost of %s to %s", (known, shown) => {
  expect(formatCost(cost(known))).toBe(shown);
});

test.each([
  ["0.00423877", "At least $0.0042"], // Rounding up would claim more than is known.
  ["0.00000001", "At least $0.00000001"],
  ["0.00000000", "Not yet known"],
])("never overstates or hides what is known of an incomplete cost (%s)", (known, shown) => {
  expect(formatCost(cost(known, false))).toBe(shown);
});

test("keeps every digit where the exact amount belongs", () => {
  expect(formatExactCost(cost("0.00423817"))).toBe("$0.00423817");
  expect(formatExactCost(cost("0.00423817", false))).toBe("At least $0.00423817");
  expect(formatExactCost(cost("0", false))).toBe("Not yet known");
  expect(formatExactCost(null)).toBe("Nothing was spent");
});

test("a small estimate is never shown as zero", () => {
  expect(formatRoughly("0.00000100")).toBe("Less than $0.0001");
  expect(formatRoughly("0")).toBe("$0.00");
});
