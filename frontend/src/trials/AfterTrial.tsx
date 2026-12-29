import { useContext, useEffect, useRef, useState } from "react";
import { isSignedOut } from "../api";
import { SessionEnd } from "../session/session";
import { Button } from "../ui/Button";
import { StatusMessage } from "../ui/StatusMessage";
import { RerunDialog } from "./RerunDialog";
import { saveExport, type ExportKind, type StoredTrial } from "./trials";

/** What can be done with an ended trial. Neither changes it. */
export function AfterTrial({ trial }: { trial: StoredTrial }) {
  const [asksToRerun, setAsksToRerun] = useState(false);
  return (
    <section id="after-trial" className="trial-part" aria-labelledby="after-trial-title">
      <h3 id="after-trial-title">Export and rerun</h3>
      <div className="after-trial">
        <Downloads trialId={trial.id} />
        <div>
          <h4>Run this setup again</h4>
          <p>
            Opening this page only shows the saved results. A rerun is a new trial: it asks the same
            models the same questions again
            {trial.simulated ? "." : ", and it costs money again."} You see the setup and the cost
            before anything starts.
          </p>
          <Button kind="secondary" onClick={() => setAsksToRerun(true)}>
            Rerun trial
          </Button>
        </div>
      </div>
      {asksToRerun && <RerunDialog trial={trial} onClose={() => setAsksToRerun(false)} />}
    </section>
  );
}

const files = [
  {
    kind: "protocol",
    button: "Download trial protocol",
    text: "The setup, every argument and judgment, and which version of the case was used.",
  },
  {
    kind: "ledger",
    button: "Download model-call ledger",
    text: "Every call with its model, attempt, time, tokens and cost.",
  },
] as const;

type Download =
  | { status: "idle" }
  | { status: "loading" | "failed"; kind: ExportKind }
  | { status: "done"; name: string };

function Downloads({ trialId }: { trialId: string }) {
  const [download, setDownload] = useState<Download>({ status: "idle" });
  const endSession = useContext(SessionEnd);
  const request = useRef<AbortController>(null);
  useEffect(() => () => request.current?.abort(), []);

  const save = async (kind: ExportKind) => {
    if (download.status === "loading") return;
    const controller = new AbortController();
    request.current = controller;
    setDownload({ status: "loading", kind });
    try {
      const name = await saveExport(trialId, kind, controller.signal);
      if (!controller.signal.aborted) setDownload({ status: "done", name });
    } catch (error) {
      if (controller.signal.aborted) return;
      if (isSignedOut(error)) endSession();
      else setDownload({ status: "failed", kind });
    }
  };

  return (
    <div>
      <h4>Download the records</h4>
      <p>
        Two JSON files, made from the saved records. They don’t contain the case text. Your own
        judgment isn’t included.
      </p>
      <p>
        The arguments can quote the case, so keep the files private and don’t share them publicly.
      </p>
      <ul>
        {files.map(({ kind, button, text }) => (
          <li key={kind}>
            <Button
              kind="secondary"
              aria-describedby={`about-${kind}`}
              onClick={() => void save(kind)}
            >
              {button}
            </Button>
            <p id={`about-${kind}`} className="note">
              {text}
            </p>
          </li>
        ))}
      </ul>
      {download.status === "loading" && (
        <StatusMessage kind="loading">Preparing the file…</StatusMessage>
      )}
      {download.status === "done" && (
        <StatusMessage kind="success">Downloaded {download.name}</StatusMessage>
      )}
      {download.status === "failed" && (
        <StatusMessage kind="error">
          The {download.kind === "protocol" ? "protocol" : "ledger"} couldn’t be downloaded. Check
          your connection, then try again.
        </StatusMessage>
      )}
    </div>
  );
}
