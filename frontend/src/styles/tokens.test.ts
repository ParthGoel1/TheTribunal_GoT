// NFR-05: text tokens meet WCAG AA, and neither side is visually favored.
import { expect, test } from "vitest";
import css from "./tokens.css?raw";

function luminance(token: string): number {
  const hex = new RegExp(`--${token}:\\s*#([0-9a-f]{6});`, "i").exec(css)?.[1];
  if (!hex) throw new Error(`Missing color token: ${token}`);
  const [r, g, b] = [0, 2, 4].map((start) => {
    const channel = parseInt(hex.slice(start, start + 2), 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (light + 0.05) / (dark + 0.05);
}

test.each([
  ["color-ink", "color-ground"],
  ["color-ink", "color-sheet"],
  ["color-ink-soft", "color-ground"],
  ["color-ink-soft", "color-sheet"],
  ["color-ink-soft", "color-quote"],
  ["color-ink-soft", "color-stone"],
  ["color-damson", "color-ground"],
  ["color-danger", "color-ground"],
  ["color-on-damson", "color-damson"],
  ["color-on-damson", "color-damson-deep"],
  ["color-danger", "color-sheet"],
  ["color-defence", "color-sheet"],
  ["color-prosecution", "color-sheet"],
])("%s on %s reaches 4.5:1", (text, background) => {
  expect(contrast(text, background)).toBeGreaterThanOrEqual(4.5);
});

test("control borders reach 3:1 on the sheet", () => {
  expect(contrast("color-control", "color-sheet")).toBeGreaterThanOrEqual(3);
});

test("defence and prosecution carry nearly equal visual weight", () => {
  const difference =
    contrast("color-defence", "color-sheet") - contrast("color-prosecution", "color-sheet");
  expect(Math.abs(difference)).toBeLessThan(0.5);
});
