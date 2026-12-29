import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { ApiError, isSignedOut } from "../api";
import { formatReserved, formatRoughly } from "../format";
import { navigate } from "../router";
import { SessionEnd } from "../session/session";
import { roleNames, roleIds } from "../setup/roles";
import { Button } from "../ui/Button";
import { Drawer } from "../ui/Drawer";
import { StatusMessage } from "../ui/StatusMessage";
import { useRequest } from "../useRequest";
import { refusal } from "./refusal";
import {
  loadRerunPlan,
  startRerun,
  versionName,
  type Obstacle,
  type RerunPlan,
  type StoredTrial,
} from "./trials";

type RerunDialogProps = { trial: StoredTrial; onClose: () => void };

/** Shows what a rerun would do and cost now. Only its own button starts one. */
export function RerunDialog({ trial, onClose }: RerunDialogProps) {
  const load = useCallback((signal: AbortSignal) => loadRerunPlan(trial.id, signal), [trial.id]);
  const { state, retry, container } = useRequest<RerunPlan, HTMLDivElement>(load);
  return (
    <Drawer title="Rerun this trial?" onClose={onClose} ready={state.status === "ready"}>
      <div ref={container} tabIndex={-1} className="rerun">
        {state.status === "loading" && (
          <StatusMessage kind="loading">Checking whether this setup can run again…</StatusMessage>
        )}
        {state.status === "error" && (
          <>
            <StatusMessage kind="error">
              The setup couldn’t be checked, so nothing was started.{" "}
              {state.error instanceof ApiError && state.error.code.startsWith("case_assets")
                ? "The approved case files aren’t available on this server."
                : "Check your connection, then try again."}
            </StatusMessage>
            <Button onClick={retry}>Try again</Button>
          </>
        )}
        {state.status === "ready" && (
          <Confirmation trial={trial} plan={state.data} onClose={onClose} />
        )}
      </div>
    </Drawer>
  );
}

type Start = { status: "idle" | "starting" } | { status: "refused"; reason: string };

function Confirmation({ trial, plan, onClose }: RerunDialogProps & { plan: RerunPlan }) {
  const [obstacles, setObstacles] = useState(plan.obstacles);
  const [start, setStart] = useState<Start>({ status: "idle" });
  // Names this one intended start. It is kept while the outcome is unknown, so a repeat is harmless.
  const requestId = useRef<string>(null);
  const isStarting = useRef(false);
  const isOpen = useRef(true);
  const endSession = useContext(SessionEnd);
  useEffect(() => {
    isOpen.current = true;
    return () => {
      isOpen.current = false;
    };
  }, []);

  const { estimate } = plan;
  if (obstacles.length > 0 || !estimate) return <Impossible obstacles={obstacles} />;

  const confirm = async () => {
    if (isStarting.current) return;
    isStarting.current = true;
    setStart({ status: "starting" });
    requestId.current ??= crypto.randomUUID();
    try {
      const id = await startRerun(trial.id, requestId.current);
      if (isOpen.current) navigate(`/trials/${id}`, { rerun: true });
      return;
    } catch (error) {
      isStarting.current = false;
      if (!isOpen.current) return;
      if (!(error instanceof ApiError) || !error.code) {
        return setStart({
          status: "refused",
          reason:
            "It isn’t clear whether the rerun started. Check your connection. It’s safe to try again: this can’t start two trials.",
        });
      }
      requestId.current = null; // The API refused, so nothing is left to repeat.
      if (isSignedOut(error)) return endSession();
      if (error.code === "active_trial") {
        return navigate(`/trials/${String(error.detail.trial_id)}`, { redirected: true });
      }
      if (error.code === "rerun_incompatible") {
        return setObstacles(error.detail.obstacles as Obstacle[]);
      }
      setStart({ status: "refused", reason: refusal(error.code) });
    }
  };

  const chosen = [...new Set(Object.values(plan.assignments))];
  return (
    <>
      <ul className="rerun-notes">
        <li>
          Every participant answers afresh, so the arguments and verdicts can be different this time.
        </li>
        <li>
          {estimate.synthetic
            ? "This is a simulated trial. It uses a fake model and costs nothing."
            : "This asks real models and costs money again."}
        </li>
        <li>
          The rerun gets its own page and records. This trial, its results and your judgment of it
          stay as they are.
        </li>
        {plan.schedule_changed && (
          <li>
            Calls are now sent on a different schedule than in this trial, so a rerun can take longer
            or cope better with a busy model. The participants still get the same questions.
          </li>
        )}
        <li>
          No earlier argument is reused if an advocate fails
          {trial.recovery_allowed && ", although this trial allowed it"}.
        </li>
      </ul>

      <h3>Setup</h3>
      <p>{versionName(plan.mode)}</p>
      <dl>
        {chosen.length === 1 ? (
          <div>
            <dt>All seven participants</dt>
            <dd>{chosen[0]}</dd>
          </div>
        ) : (
          roleIds.map((role) => (
            <div key={role}>
              <dt>{roleNames[role]}</dt>
              <dd>{plan.assignments[role]}</dd>
            </div>
          ))
        )}
      </dl>

      <h3>Cost at current prices</h3>
      <dl>
        <div>
          <dt>Estimated cost</dt>
          <dd>{formatRoughly(estimate.estimated_usd)}</dd>
        </div>
        <div>
          <dt>Reserved from the budget</dt>
          <dd>{formatReserved(estimate.maximum_usd)}</dd>
        </div>
      </dl>
      <p className="note">
        {estimate.synthetic
          ? "These amounts use invented prices. Nothing is charged."
          : "The provider sets the real cost, which could be higher than the reserved amount."}
      </p>

      {estimate.refusal && (
        <StatusMessage kind="error">{refusal(estimate.refusal)}</StatusMessage>
      )}
      {start.status === "refused" && <StatusMessage kind="error">{start.reason}</StatusMessage>}
      {start.status === "starting" && (
        <StatusMessage kind="loading">Starting the rerun…</StatusMessage>
      )}
      <div className="rerun-actions">
        {!estimate.refusal && (
          <Button onClick={() => void confirm()}>
            {estimate.synthetic ? "Start simulated rerun" : "Start paid rerun"}
          </Button>
        )}
        <Button kind="secondary" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </>
  );
}

function Impossible({ obstacles }: { obstacles: Obstacle[] }) {
  return (
    <>
      <StatusMessage kind="error">This trial can’t be run again with the same setup.</StatusMessage>
      <ul className="rerun-notes">
        {obstacles.map(({ code, message }) => (
          <li key={code}>{message}</li>
        ))}
      </ul>
      <p>
        Tribunal never replaces a model or a prompt by itself. The saved results can still be read
        and exported. To use what is available now, configure a new trial.
      </p>
    </>
  );
}
