import { useEffect, useId, useRef, type ReactNode, type RefObject } from "react";
import { Button } from "./Button";

type DrawerProps = {
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** Remembers how far the reader got, so that reopening the drawer continues there. */
  position?: RefObject<number>;
  /** False while the content is still loading, so there is nothing to continue in yet. */
  ready?: boolean;
};

/**
 * Reading matter beside the page. The browser's modal dialog keeps the focus inside, makes the page
 * behind it unusable and closes on Escape. The page itself never moves.
 */
export function Drawer({ title, onClose, children, position, ready = true }: DrawerProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const headingId = useId();
  useEffect(() => {
    const element = dialog.current!;
    const opener = document.activeElement;
    element.showModal();
    return () => {
      element.close();
      if (opener instanceof HTMLElement) opener.focus({ preventScroll: true });
    };
  }, []);
  useEffect(() => {
    if (ready && position) content.current!.scrollTop = position.current;
  }, [ready, position]);

  return (
    <dialog
      ref={dialog}
      className="drawer"
      aria-labelledby={headingId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      // Only the backdrop belongs to the dialog itself; everything else is inside its children.
      onClick={(event) => event.target === dialog.current && onClose()}
    >
      <div className="drawer-sheet">
        <div className="drawer-title">
          <h2 id={headingId}>{title}</h2>
          <Button kind="secondary" onClick={onClose}>
            Close
          </Button>
        </div>
        <div
          className="drawer-content"
          ref={content}
          tabIndex={0}
          role="region"
          aria-labelledby={headingId}
          onScroll={(event) => {
            if (position && ready) position.current = event.currentTarget.scrollTop;
          }}
        >
          {children}
        </div>
      </div>
    </dialog>
  );
}
