// NFR-05: reading matter beside the page.
import { fireEvent, render, screen } from "@testing-library/react";
import { useRef, useState } from "react";
import { expect, test } from "vitest";
import { Drawer } from "./Drawer";

function Page() {
  const [open, setOpen] = useState(false);
  const position = useRef(0);
  return (
    <>
      <button onClick={() => setOpen(true)}>Open</button>
      {open && (
        <Drawer title="Record" onClose={() => setOpen(false)} position={position}>
          <p>Long text</p>
        </Drawer>
      )}
    </>
  );
}

function openIt() {
  const opener = screen.getByRole("button", { name: "Open" });
  opener.focus();
  fireEvent.click(opener);
  return opener;
}

test("has a name, closes with its button and returns the focus", () => {
  render(<Page />);
  const opener = openIt();
  expect(screen.getByRole("dialog", { name: "Record" })).toBeVisible();
  expect(opener).not.toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(opener).toHaveFocus();
});

test("closes on Escape, which the browser reports as a cancel event", () => {
  render(<Page />);
  const opener = openIt();
  fireEvent(screen.getByRole("dialog"), new Event("cancel", { cancelable: true }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(opener).toHaveFocus();
});

test("closes on a click beside it, but not on one inside", () => {
  render(<Page />);
  openIt();
  fireEvent.click(screen.getByText("Long text"));
  expect(screen.getByRole("dialog")).toBeVisible();
  fireEvent.click(screen.getByRole("dialog"));
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("continues where the reader stopped", () => {
  render(<Page />);
  openIt();
  const content = () => screen.getByRole("region", { name: "Record" });
  content().scrollTop = 340;
  fireEvent.scroll(content());
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  openIt();
  expect(content().scrollTop).toBe(340);
});
