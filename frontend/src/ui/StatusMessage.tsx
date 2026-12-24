import type { ReactNode } from "react";

type StatusKind = "loading" | "success" | "error";

const iconPaths: Record<StatusKind, string> = {
  loading: "M12 3a9 9 0 1 1-9 9",
  success: "M12 3a9 9 0 1 1 0 18a9 9 0 0 1 0-18M8 12.2l2.8 2.8L16 9.6",
  error: "M12 3.5 22 20.5H2ZM12 10v4.5M12 17.4v.1",
};

/** Each state differs in icon and wording, so color is never the only signal. */
export function StatusMessage({ kind, children }: { kind: StatusKind; children: ReactNode }) {
  return (
    <p className={`status status-${kind}`} role={kind === "error" ? "alert" : "status"}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d={iconPaths[kind]} />
      </svg>
      <span>{children}</span>
    </p>
  );
}
