import { useEffect, useRef } from "react";
import "./App.css";
import { CaseBriefing } from "./case/CaseBriefing";
import { checkHealth } from "./health";
import { Link, usePath } from "./router";
import { SessionEnd } from "./session/session";
import { SignIn } from "./session/SignIn";
import { SiteNav } from "./session/SiteNav";
import { useSession } from "./session/useSession";
import { TrialSetup } from "./setup/TrialSetup";
import { StorageStatus } from "./StorageStatus";
import { TrialHistory } from "./trials/TrialHistory";
import { TrialPage } from "./trials/TrialPage";
import { Button } from "./ui/Button";
import { ChamberArches } from "./ui/ChamberArches";
import { Panel } from "./ui/Panel";
import { StatusMessage } from "./ui/StatusMessage";
import { useRequest } from "./useRequest";

type Page = { name: "home" | "history" | "missing" } | { name: "trial"; id: string };

function pageAt(path: string): Page {
  if (path === "/") return { name: "home" };
  if (path === "/trials") return { name: "history" };
  const id = /^\/trials\/([^/]+)$/.exec(path)?.[1];
  return id ? { name: "trial", id } : { name: "missing" };
}

const titles: Record<Page["name"], string> = {
  home: "Tribunal",
  history: "Your trials – Tribunal",
  trial: "Trial – Tribunal",
  missing: "Page not found – Tribunal",
};

export function App() {
  const { state, retry, container } = useRequest<void, HTMLElement>(checkHealth);
  const health = state.status;
  const path = usePath();
  const page = pageAt(path);
  const { session, notice, change, end, retry: retrySession } = useSession(health === "ready");
  const signedIn = session.status === "signed_in";

  useEffect(() => {
    document.title = titles[page.name];
  }, [page.name]);

  // Tell screen readers and keyboards about a new page, but leave the first one alone.
  const main = useRef<HTMLElement>(null);
  const shown = useRef(path);
  const focusPage = () => {
    const heading = main.current?.querySelector("h2");
    if (!heading) return;
    heading.tabIndex = -1;
    heading.focus();
  };
  useEffect(() => {
    if (shown.current === path) return;
    shown.current = path;
    window.scrollTo(0, 0);
    focusPage();
  }, [path]);
  const justSignedIn = useRef(false);
  useEffect(() => {
    if (signedIn && justSignedIn.current) focusPage();
    justSignedIn.current = false;
  }, [signedIn]);

  const needsReviewer = page.name !== "missing";
  return (
    <SessionEnd value={end}>
      <header>
        <div className="masthead">
          <div className="columns">
            <div className="title">
              <h1>Tribunal</h1>
              <p className="lead">
                Seven AI participants. Three independent judgments. One human decision.
              </p>
            </div>
            <ChamberArches />
          </div>
        </div>
        {signedIn && (
          <SiteNav
            reviewer={session.reviewer}
            onSignedOut={() =>
              change({ status: "signed_out", reviewer: null }, "You’ve signed out.")
            }
          />
        )}
      </header>
      <main ref={main}>
        {(page.name === "home" || health !== "ready") && (
          <div className="columns">
            <div className="intro">
              <h2>The final judgment is yours</h2>
              <p>
                Tribunal sets out competing arguments and separate judgments. It never combines them
                into a verdict of its own.
              </p>
              <p className="note">
                Trials are simulated for now: a fake model writes placeholder text, and no AI is
                used.
              </p>
            </div>
            <Panel title="Service status" ref={container}>
              {health === "loading" && (
                <StatusMessage kind="loading">Checking service…</StatusMessage>
              )}
              {health === "ready" && (
                <>
                  <StatusMessage kind="success">Service is running</StatusMessage>
                  <StorageStatus />
                </>
              )}
              {health === "error" && (
                <>
                  <StatusMessage kind="error">
                    Service is unavailable. Check your connection, then try again.
                  </StatusMessage>
                  <Button onClick={retry}>Try again</Button>
                </>
              )}
            </Panel>
          </div>
        )}
        {health === "ready" && page.name === "missing" && (
          <section className="page">
            <h2>Page not found</h2>
            <p className="page-link">
              <Link href="/">Go to the start page</Link>
            </p>
          </section>
        )}
        {health === "ready" && needsReviewer && !signedIn && (
          <div className="entry">
            {session.status === "loading" && (
              <StatusMessage kind="loading">Checking whether you’re signed in…</StatusMessage>
            )}
            {session.status === "failed" && (
              <Panel title="Reviewer sign-in">
                <StatusMessage kind="error">
                  It isn’t clear whether you’re signed in. Check your connection, then try again.
                </StatusMessage>
                <Button onClick={retrySession}>Check again</Button>
              </Panel>
            )}
            {session.status === "unavailable" && (
              <Panel title="Reviewer sign-in">
                <p className="note">
                  Sign-in isn’t available on this server, because its trial storage isn’t ready.
                  Samples still work.
                </p>
                <Button kind="secondary" onClick={retrySession}>
                  Check again
                </Button>
              </Panel>
            )}
            {session.status === "signed_out" && (
              <SignIn
                notice={notice}
                onSignedIn={(next) => {
                  justSignedIn.current = true;
                  change(next);
                }}
              />
            )}
          </div>
        )}
        {health === "ready" && page.name === "home" && session.status !== "loading" && (
          <>
            {signedIn && <CaseBriefing />}
            <TrialSetup
              // Starts afresh, so that nothing from one reviewer is left for the next.
              key={session.status}
              access={session.status === "failed" ? "unavailable" : session.status}
            />
          </>
        )}
        {signedIn && page.name === "history" && <TrialHistory />}
        {signedIn && page.name === "trial" && <TrialPage key={page.id} id={page.id} />}
      </main>
      <footer>
        <p>
          Set in Alegreya and Alegreya Sans.{" "}
          <a href="/licenses/third-party.txt">Third-party licenses</a>
        </p>
      </footer>
    </SessionEnd>
  );
}
