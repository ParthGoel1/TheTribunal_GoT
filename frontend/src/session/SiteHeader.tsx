import { useState } from "react";
import { isSignedOut } from "../api";
import { Link, usePath } from "../router";
import { Button } from "../ui/Button";
import { ArchesMark } from "../ui/ChamberArches";
import { StatusMessage } from "../ui/StatusMessage";
import { signOut, type Reviewer } from "./session";

const pages = [
  { path: "/", name: "Case briefing" },
  { path: "/new-trial", name: "New trial" },
  { path: "/trials", name: "Your trials" },
];

/** A trial belongs to the history, so its page keeps that destination marked. */
const isWithin = (path: string, page: string) =>
  path === page || (page !== "/" && path.startsWith(`${page}/`));

type SiteHeaderProps = {
  /** Null for a visitor, who only gets the name of the site. */
  reviewer: Reviewer | null;
  onSignedOut: () => void;
};

export function SiteHeader({ reviewer, onSignedOut }: SiteHeaderProps) {
  const path = usePath();
  const [failed, setFailed] = useState(false);
  const leave = async () => {
    setFailed(false);
    try {
      await signOut();
    } catch (error) {
      if (!isSignedOut(error)) return setFailed(true);
    }
    onSignedOut();
  };
  return (
    <header className="site-header on-damson">
      <div className="site-bar">
        <h1>
          <Link href="/">
            <ArchesMark />
            Tribunal
          </Link>
        </h1>
        {reviewer && (
          <>
            <nav aria-label="Pages">
              {pages.map((page) => (
                <Link
                  key={page.path}
                  href={page.path}
                  aria-current={
                    path === page.path ? "page" : isWithin(path, page.path) ? "true" : undefined
                  }
                >
                  {page.name}
                </Link>
              ))}
            </nav>
            <div className="site-reviewer">
              <p>
                <span>Signed in as </span>
                <strong>{reviewer.label}</strong>
              </p>
              <Button kind="secondary" onClick={() => void leave()}>
                Sign out
              </Button>
            </div>
          </>
        )}
      </div>
      {failed && (
        <div className="site-problem">
          <StatusMessage kind="error">
            Signing out didn’t work, so you’re still signed in. Try again.
          </StatusMessage>
        </div>
      )}
    </header>
  );
}
