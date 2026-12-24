import { useId, type ReactNode, type Ref } from "react";

type PanelProps = {
  title: string;
  level?: 2 | 3;
  children: ReactNode;
  ref?: Ref<HTMLElement>;
};

/** A titled region. It can receive focus from code when its content is replaced. */
export function Panel({ title, level = 2, children, ref }: PanelProps) {
  const headingId = useId();
  const Heading = `h${level}` as const;
  return (
    <section className="panel" aria-labelledby={headingId} tabIndex={-1} ref={ref}>
      <Heading id={headingId}>{title}</Heading>
      {children}
    </section>
  );
}
