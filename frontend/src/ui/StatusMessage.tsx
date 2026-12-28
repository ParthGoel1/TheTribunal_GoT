import type { ReactNode } from "react";

export type StatusKind =
  "loading" | "success" | "error" | "waiting" | "skipped" | "reused" | "unknown";

const iconPaths: Record<StatusKind, string> = {
  loading: "M12 3a9 9 0 1 1-9 9",
  success: "M12 3a9 9 0 1 1 0 18a9 9 0 0 1 0-18M8 12.2l2.8 2.8L16 9.6",
  error: "M12 3.5 22 20.5H2ZM12 10v4.5M12 17.4v.1",
  waiting: "M12 3a9 9 0 1 1 0 18a9 9 0 0 1 0-18M12 7.5V12l3 2",
  skipped: "M12 3a9 9 0 1 1 0 18a9 9 0 0 1 0-18M8 12h8",
  reused: "M4 9h12a4 4 0 0 1 0 8H9M8 5 4 9l4 4",
  unknown: "M12 3a9 9 0 1 1 0 18a9 9 0 0 1 0-18M9.6 9.6a2.4 2.4 0 1 1 3.4 2.2q-1 .5-1 1.6M12 16.4v.1",
};

export function StatusIcon({ kind }: { kind: StatusKind }) {
  return (
    <svg className={`status-icon status-${kind}`} viewBox="0 0 24 24" aria-hidden="true">
      <path d={iconPaths[kind]} />
    </svg>
  );
}

/** Each state differs in icon and wording, so color is never the only signal. */
export function StatusMessage({ kind, children }: { kind: StatusKind; children: ReactNode }) {
  return (
    <p className={`status status-${kind}`} role={kind === "error" ? "alert" : "status"}>
      <StatusIcon kind={kind} />
      <span>{children}</span>
    </p>
  );
}
