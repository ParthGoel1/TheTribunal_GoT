import "./App.css";
import { CaseBriefing } from "./case/CaseBriefing";
import { checkHealth } from "./health";
import { TrialSetup } from "./setup/TrialSetup";
import { StorageStatus } from "./StorageStatus";
import { Button } from "./ui/Button";
import { ChamberArches } from "./ui/ChamberArches";
import { Panel } from "./ui/Panel";
import { StatusMessage } from "./ui/StatusMessage";
import { useRequest } from "./useRequest";

export function App() {
  const { state, retry, container } = useRequest<void, HTMLElement>(checkHealth);
  const health = state.status;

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
      <main>
        <div className="columns">
          <div className="intro">
            <h2>The final judgment is yours</h2>
            <p>
              Tribunal sets out competing arguments and separate judgments. It never combines them
              into a verdict of its own.
            </p>
            <p className="note">Trials aren’t available yet.</p>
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
        {health === "ready" && (
          <>
            <CaseBriefing />
            <TrialSetup />
          </>
        )}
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
