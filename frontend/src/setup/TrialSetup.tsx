import { useState } from "react";
import { SampleResults } from "../results/SampleResults";
import type { Trial } from "../results/trial";
import { Button } from "../ui/Button";
import { Panel } from "../ui/Panel";
import { StatusMessage } from "../ui/StatusMessage";
import { useRequest } from "../useRequest";
import { loadModels, type ModelList } from "./api";
import { SetupForm } from "./SetupForm";
import "./setup.css";

/** Whether trials can be started here: only by a reviewer, and only if they can be saved. */
export type Access = "signed_in" | "signed_out" | "unavailable";

export function TrialSetup({ access }: { access: Access }) {
  const { state, retry, container } = useRequest<ModelList, HTMLElement>(loadModels);
  const [sample, setSample] = useState<Trial | null>(null);
  return (
    <div className="setup">
      <Panel title="Set up a trial" ref={container}>
        {state.status === "loading" && (
          <StatusMessage kind="loading">Loading models…</StatusMessage>
        )}
        {state.status === "error" && (
          <>
            <StatusMessage kind="error">
              The models couldn’t be loaded. Check your connection, then try again.
            </StatusMessage>
            <Button onClick={retry}>Try again</Button>
          </>
        )}
        {state.status === "ready" && (
          <SetupForm list={state.data} access={access} onSample={setSample} />
        )}
      </Panel>
      {sample && <SampleResults trial={sample} />}
    </div>
  );
}
