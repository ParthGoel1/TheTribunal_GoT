import { useState } from "react";
import { SampleResults } from "../results/SampleResults";
import type { Trial } from "../results/trial";
import { Button } from "../ui/Button";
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
  // With real models there are no public samples.
  const live = state.status === "ready" && !state.data.synthetic;
  return (
    <>
      <section className="page setup" aria-labelledby="setup-title" tabIndex={-1} ref={container}>
        <h2 id="setup-title">
          {access === "signed_in" ? "Configure a trial" : "See how a trial works"}
        </h2>
        <p className="page-lead">
          {access === "signed_in"
            ? "The case, the profiles and the steps are the same in both versions. Only the models differ."
            : live
              ? "Choose a version to see which models take part."
              : "Choose a version, then look at sample results about an invented case."}
        </p>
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
      </section>
      {sample && <SampleResults trial={sample} />}
    </>
  );
}
