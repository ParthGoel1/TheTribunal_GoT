import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";

type ReaderEntry = { id: string; tab: ReactNode; className?: string; content: ReactNode };

type ReaderProps = {
  /** Names the group of tabs. */
  label: string;
  entries: ReaderEntry[];
  /** The entry being read, or null to show all of them beside each other. */
  active: string | null;
  onChange: (active: string | null) => void;
  /** The choice between one entry and all of them. Without it, there is always one. */
  oneAtATime?: string;
  together?: string;
  className: string;
};

/**
 * One long text at a time, with the others one step away. Every text is complete and stays in the
 * page, so changing between them asks for nothing.
 */
export function Reader(props: ReaderProps) {
  const { label, entries, active, onChange, oneAtATime, together, className } = props;
  const root = useRef<HTMLDivElement>(null);
  const base = useId();

  const select = (id: string) => {
    onChange(id);
    // A new text starts at its beginning, even if the last one was read halfway.
    if ((root.current?.getBoundingClientRect().top ?? 0) < 0) root.current?.scrollIntoView?.();
  };
  const move = (event: KeyboardEvent) => {
    const index = entries.findIndex(({ id }) => id === active);
    const last = entries.length - 1;
    const next = {
      ArrowRight: index === last ? 0 : index + 1,
      ArrowLeft: index === 0 ? last : index - 1,
      Home: 0,
      End: last,
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    select(entries[next]!.id);
    root.current?.querySelectorAll<HTMLElement>('[role="tab"]')[next]?.focus({ preventScroll: true });
  };

  return (
    <div className={`reader ${className}`} ref={root}>
      {together && (
        <div className="reader-views" role="group" aria-label={`${label}: view`}>
          <button
            type="button"
            aria-pressed={active !== null}
            onClick={() => active === null && onChange(entries[0]!.id)}
          >
            {oneAtATime}
          </button>
          <button type="button" aria-pressed={active === null} onClick={() => onChange(null)}>
            {together}
          </button>
        </div>
      )}
      {active !== null && (
        <div className="reader-tabs" role="tablist" aria-label={label} onKeyDown={move}>
          {entries.map(({ id, tab, className: own = "" }) => (
            <button
              key={id}
              type="button"
              role="tab"
              id={`${base}-tab-${id}`}
              className={own}
              aria-selected={id === active}
              aria-controls={`${base}-${id}`}
              tabIndex={id === active ? 0 : -1}
              onClick={() => select(id)}
            >
              {tab}
            </button>
          ))}
        </div>
      )}
      <div className={active === null ? "reader-together" : undefined}>
        {entries.map(({ id, content, className: own }) => (
          <div
            key={id}
            className={own}
            id={`${base}-${id}`}
            hidden={active !== null && id !== active}
            data-entry={id}
            tabIndex={-1}
            {...(active === null
              ? {}
              : { role: "tabpanel", "aria-labelledby": `${base}-tab-${id}` })}
          >
            {content}
          </div>
        ))}
      </div>
    </div>
  );
}
