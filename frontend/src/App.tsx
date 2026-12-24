import { useEffect, useRef, useState } from "react";
import "./App.css";
import { checkHealth } from "./health";
import { Button } from "./ui/Button";
import { ChamberArches } from "./ui/ChamberArches";
import { Panel } from "./ui/Panel";
import { StatusMessage } from "./ui/StatusMessage";

type HealthState = "loading" | "healthy" | "error";

export function App() {
  const [health, setHealth] = useState<HealthState>("loading");
  const [attempt, setAttempt] = useState(0);
  const servicePanel = useRef<HTMLElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    const settle = (state: HealthState) => {
      if (!controller.signal.aborted) setHealth(state);
    };
    checkHealth(controller.signal).then(
      () => settle("healthy"),
      () => settle("error"),
    );
    return () => controller.abort();
  }, [attempt]);

  const retry = () => {
    setHealth("loading");
    setAttempt((current) => current + 1);
    // The retry button is about to disappear, so keep focus in its panel.
    servicePanel.current?.focus();
  };

  return (
    <>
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
      <main className="columns">
        <div className="intro">
          <h2>The final judgment is yours</h2>
          <p>
            Tribunal sets out competing arguments and separate judgments. It never combines them
            into a verdict of its own.
          </p>
          <p className="note">Trials aren’t available yet.</p>
        </div>
        <Panel title="Service status" ref={servicePanel}>
          {health === "loading" && (
            <StatusMessage kind="loading">Checking service…</StatusMessage>
          )}
          {health === "healthy" && (
            <StatusMessage kind="success">Service is running</StatusMessage>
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
      </main>
      <footer>
        <p>
          Set in Alegreya and Alegreya Sans.{" "}
          <a href="/licenses/third-party.txt">Third-party licenses</a>
        </p>
      </footer>
    </>
  );
}
