import { useEffect, useState, type ReactNode } from "react";

/** Moves to a part of the page, and tells keyboards and screen readers about it. */
export function goTo(id: string) {
  const target = document.getElementById(id);
  if (!target) return;
  target.scrollIntoView?.({ block: "start" });
  const heading = target.querySelector<HTMLElement>("h2, h3, h4") ?? target;
  heading.tabIndex = -1;
  heading.focus({ preventScroll: true });
}

type SectionNavProps = {
  label: string;
  sections: ReadonlyArray<{ id: string; name: string }>;
  /** Stays within reach beside the links. */
  action?: ReactNode;
};

/** Links to the parts of a long page. They don't add to the browser's history. */
export function SectionNav({ label, sections, action }: SectionNavProps) {
  const current = useCurrent(sections.map(({ id }) => id).join(" "));
  return (
    <div className="section-nav">
      <nav aria-label={label}>
        {sections.map(({ id, name }) => (
          <a
            key={id}
            href={`#${id}`}
            aria-current={current === id ? "location" : undefined}
            onClick={(event) => {
              event.preventDefault();
              goTo(id);
            }}
          >
            {name}
          </a>
        ))}
      </nav>
      {action}
    </div>
  );
}

/** The section in the upper part of the window. */
function useCurrent(ids: string): string | null {
  const [current, setCurrent] = useState<string | null>(null);
  useEffect(() => {
    if (!("IntersectionObserver" in window)) return;
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) if (entry.isIntersecting) setCurrent(entry.target.id);
      },
      { rootMargin: "-25% 0px -74% 0px" },
    );
    for (const id of ids.split(" ")) {
      const section = document.getElementById(id);
      if (section) observer.observe(section);
    }
    return () => observer.disconnect();
  }, [ids]);
  return current;
}
