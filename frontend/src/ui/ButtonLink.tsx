import type { ReactNode } from "react";
import { Link } from "../router";

type ButtonLinkProps = {
  href: string;
  kind?: "primary" | "secondary";
  children: ReactNode;
  "aria-label"?: string;
};

/** Leads to another page, but is as important as a button. */
export function ButtonLink({ kind = "primary", ...props }: ButtonLinkProps) {
  return <Link {...props} className={kind === "secondary" ? "button button-secondary" : "button"} />;
}
