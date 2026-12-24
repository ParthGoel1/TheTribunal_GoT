import { useId, type ReactNode, type Ref } from "react";

type PanelProps = { title: string; children: ReactNode; ref?: Ref<HTMLElement> };

/** A titled region. It can receive focus from code when its content is replaced. */
export function Panel({ title, children, ref }: PanelProps) {
  const headingId = useId();
  return (
    <section className="panel" aria-labelledby={headingId} tabIndex={-1} ref={ref}>
      <h2 id={headingId}>{title}</h2>
      {children}
    </section>
  );
}
