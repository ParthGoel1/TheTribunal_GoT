import { useEffect, useRef } from "react";
import "./App.css";
import { CaseBriefing } from "./case/CaseBriefing";
import { ComparisonPage } from "./compare/ComparisonPage";
import { checkHealth } from "./health";
import { Link, usePath } from "./router";
import { SessionEnd } from "./session/session";
import { SignIn } from "./session/SignIn";
import { SiteHeader } from "./session/SiteHeader";
import { useSession } from "./session/useSession";
import { TrialSetup } from "./setup/TrialSetup";
import { hasStorageProblem, storageNote, StorageProblem, useStorage } from "./StorageStatus";
import { TrialHistory } from "./trials/TrialHistory";
import { TrialPage } from "./trials/TrialPage";
import { Button } from "./ui/Button";
import { ChamberArches } from "./ui/ChamberArches";
import { Panel } from "./ui/Panel";
import { StatusMessage } from "./ui/StatusMessage";
import { useRequest } from "./useRequest";

type Page =
  { name: "home" | "new-trial" | "history" | "missing" } | { name: "trial"; id: string }
  | { name: "comparison"; ids: [string, string] };

function pageAt(path: string): Page {
  if (path === "/") return { name: "home" };
  if (path === "/new-trial") return { name: "new-trial" };
  if (path === "/trials") return { name: "history" };
  const compared = /^\/trials\/compare\/([^/]+)\/([^/]+)$/.exec(path);
  if (compared) return { name: "comparison", ids: [compared[1]!, compared[2]!] };
  const id = /^\/trials\/([^/]+)$/.exec(path)?.[1];
  return id ? { name: "trial", id } : { name: "missing" };
}

const titles: Record<Page["name"], string> = {
  home: "Tribunal",
  "new-trial": "New trial – Tribunal",
  history: "Your trials – Tribunal",
  trial: "Trial – Tribunal",
  comparison: "Compare two trials – Tribunal",
  missing: "Page not found – Tribunal",
};

export function App() {
  const { state, retry, container } = useRequest<void, HTMLElement>(checkHealth);
  const health = state.status;
  const storage = useStorage();
  const path = usePath();
  const page = pageAt(path);
  const { session, notice, change, end, retry: retrySession } = useSession(health === "ready");
  const signedIn = session.status === "signed_in";
  const title =
    signedIn && page.name === "home" ? "Case briefing – Tribunal" : titles[page.name];

  useEffect(() => {
    document.title = title;
  }, [title, path]);

  // Tell screen readers and keyboards about a new page, but leave the first one alone.
  const main = useRef<HTMLElement>(null);
  const shown = useRef(path);
  const focusPage = () => {
    const heading = main.current?.querySelector("h2") ?? main.current;
    if (!heading) return;
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  };
  useEffect(() => {
    if (shown.current === path) return;
    shown.current = path;
    window.scrollTo(0, 0);
    focusPage();
  }, [path]);
  const justSignedIn = useRef(false);
  useEffect(() => {
    if (signedIn && justSignedIn.current) {
      window.scrollTo(0, 0);
      focusPage();
    }
    justSignedIn.current = false;
  }, [signedIn]);
  // After a successful retry the notice disappears, and the focus with it.
  const retried = useRef(false);
  useEffect(() => {
    if (health !== "ready" || !retried.current) return;
    retried.current = false;
    main.current?.focus();
  }, [health]);

  const isLanding = page.name === "home" && !signedIn;
  const storageProblem = health === "ready" && hasStorageProblem(storage.state);
  const entry = session.status !== "signed_in" && page.name !== "missing" && (
    <div className="entry">
      {session.status === "loading" && health === "ready" && (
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
            Sign-in isn’t available on this server, because its trial storage isn’t ready. You
            can still look at the setup below.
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
  );

  return (
    <SessionEnd value={end}>
      <a
        className="skip-link"
        href="#main"
        onClick={(event) => {
          event.preventDefault();
          main.current?.focus();
        }}
      >
        Skip to the content
      </a>
      {isLanding ? (
        <header className="masthead">
          <div className="columns">
            <div className="title">
              <h1>Tribunal</h1>
              <p className="lead">
                Seven AI participants. Three independent judgments. One human decision.
              </p>
            </div>
            <ChamberArches />
          </div>
        </header>
      ) : (
        <SiteHeader
          reviewer={session.reviewer}
          onSignedOut={() => change({ status: "signed_out", reviewer: null }, "You’ve signed out.")}
        />
      )}
      <main id="main" ref={main} tabIndex={-1}>
        {(health !== "ready" || storageProblem) && (
          <section
            className="service"
            aria-label="Service status"
            tabIndex={-1}
            ref={health === "ready" ? storage.container : container}
          >
            {health === "loading" && (
              <StatusMessage kind="loading">Checking service…</StatusMessage>
            )}
            {health === "error" && (
              <>
                <StatusMessage kind="error">
                  Service is unavailable. Check your connection, then try again.
                </StatusMessage>
                <Button
                  onClick={() => {
                    retried.current = true;
                    retry();
                    storage.retry();
                  }}
                >
                  Try again
                </Button>
              </>
            )}
            {storageProblem && <StorageProblem state={storage.state} retry={storage.retry} />}
          </section>
        )}
        {isLanding && (
          <div className="columns">
            <div className="intro">
              <h2>The final judgment is yours</h2>
              <p>
                Was Jon Snow justified in killing Daenerys Targaryen? Four AI advocates argue the
                case, and three AI judges each decide it alone.
              </p>
              <p>
                Tribunal never combines their judgments into a verdict of its own. You read them,
                check them against the record, and decide.
              </p>
            </div>
            {health === "ready" && entry}
          </div>
        )}
        {health === "ready" && !isLanding && entry}
        {health === "ready" && page.name === "missing" && (
          <section className="page">
            <h2>Page not found</h2>
            <p className="page-link">
              <Link href="/">Go to the start page</Link>
            </p>
          </section>
        )}
        {health === "ready" && isLanding && session.status !== "loading" && (
          <TrialSetup access={session.status === "signed_out" ? "signed_out" : "unavailable"} />
        )}
        {health === "ready" && signedIn && (
          <>
            {page.name === "home" && <CaseBriefing />}
            {page.name === "new-trial" && <TrialSetup access="signed_in" />}
            {page.name === "history" && <TrialHistory />}
            {page.name === "trial" && <TrialPage key={page.id} id={page.id} />}
            {page.name === "comparison" && <ComparisonPage key={path} ids={page.ids} />}
          </>
        )}
      </main>
      <footer>
        <p>
          {health === "ready" && (
            <span className="service-note">
              Service is running. {storageNote(storage.state)}{" "}
            </span>
          )}
          Set in Alegreya and Alegreya Sans.{" "}
          <a href="/licenses/third-party.txt">Third-party licenses</a>
        </p>
      </footer>
    </SessionEnd>
  );
}
