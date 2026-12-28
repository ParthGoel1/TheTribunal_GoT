import { useState } from "react";
import { isSignedOut } from "../api";
import { Link, usePath } from "../router";
import { Button } from "../ui/Button";
import { StatusMessage } from "../ui/StatusMessage";
import { signOut, type Reviewer } from "./session";

const pages = [
  { path: "/", name: "Case and setup" },
  { path: "/trials", name: "Your trials" },
];

type SiteNavProps = { reviewer: Reviewer; onSignedOut: () => void };

export function SiteNav({ reviewer, onSignedOut }: SiteNavProps) {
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
    <div className="site-nav">
      <nav aria-label="Pages">
        {pages.map((page) => (
          <Link
            key={page.path}
            href={page.path}
            aria-current={path === page.path ? "page" : undefined}
          >
            {page.name}
          </Link>
        ))}
      </nav>
      <p>
        Signed in as <strong>{reviewer.label}</strong>
      </p>
      <Button kind="secondary" onClick={() => void leave()}>
        Sign out
      </Button>
      {failed && (
        <StatusMessage kind="error">
          Signing out didn’t work, so you’re still signed in. Try again.
        </StatusMessage>
      )}
    </div>
  );
}
