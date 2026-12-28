import { useContext, useEffect, useState, type ReactNode } from "react";
import { ApiError, isSignedOut } from "../api";
import { formatCost, formatDate, formatDuration } from "../format";
import { foreseen } from "../results/CallDetails";
import { TrialView } from "../results/TrialView";
import { Link } from "../router";
import { SessionEnd } from "../session/session";
import { StatusMessage } from "../ui/StatusMessage";
import { isActive, loadTrial, versionNames, type StoredTrial } from "./trials";
import "./trials.css";

const POLL_MS = 1500;
const RETRY_MS = 5000;

type Problem = "missing" | "unreachable" | null;

/** Loads a trial, and keeps loading it while it runs. The trial never depends on this page. */
function useTrial(id: string) {
  const [trial, setTrial] = useState<StoredTrial | null>(null);
  const [problem, setProblem] = useState<Problem>(null);
  const endSession = useContext(SessionEnd);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const ask = async () => {
      let wait: number | null;
      try {
        const next = await loadTrial(id, controller.signal);
        if (controller.signal.aborted) return;
        setTrial(next);
        setProblem(null);
        wait = isActive(next) ? POLL_MS : null;
      } catch (error) {
        if (controller.signal.aborted) return;
        if (isSignedOut(error)) return endSession();
        const missing = error instanceof ApiError && error.status === 404;
        setProblem(missing ? "missing" : "unreachable");
        wait = missing ? null : RETRY_MS;
      }
      if (wait !== null) timer = setTimeout(() => void ask(), wait);
    };
    void ask();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [id, endSession]);

  return { trial, problem };
}

export function TrialPage({ id }: { id: string }) {
  const { trial, problem } = useTrial(id);
  const redirected = (window.history.state as { redirected?: boolean } | null)?.redirected;

  if (!trial) {
    return (
      <section className="results page">
        <h2>Trial</h2>
        {problem === null && <StatusMessage kind="loading">Loading the trial…</StatusMessage>}
        {problem === "unreachable" && (
          <StatusMessage kind="error">
            The trial couldn’t be loaded. Trying again every few seconds.
          </StatusMessage>
        )}
        {problem === "missing" && (
          <>
            <StatusMessage kind="error">There’s no trial here that you can open.</StatusMessage>
            <p className="page-link">
              <Link href="/trials">Your trials</Link>
            </p>
          </>
        )}
      </section>
    );
  }
  return (
    <section className="results page">
      <h2>{trial.simulated ? "Simulated trial" : "Trial"}</h2>
      {redirected && isActive(trial) && (
        <StatusMessage kind="waiting">
          You already have this trial in progress, so no new one was started.
        </StatusMessage>
      )}
      {trial.simulated && (
        <p className="sample-notice">
          A fake model wrote this placeholder text. No AI was used, and the verdicts mean nothing
          about the case.
        </p>
      )}
      {problem && (
        <StatusMessage kind="error">
          This page isn’t up to date, because the server can’t be reached. The trial goes on without
          it. Trying again every few seconds.
        </StatusMessage>
      )}
      <TrialView trial={trial} tag={trial.simulated ? "Simulated" : undefined} />
      <TrialFacts trial={trial} />
    </section>
  );
}

function TrialFacts({ trial }: { trial: StoredTrial }) {
  const unknownCosts = trial.cost && !trial.cost.complete;
  return (
    <section className="facts" aria-labelledby="facts-title">
      <h3 id="facts-title">About this trial</h3>
      <dl>
        <Fact name="Setup">{versionNames[trial.mode]}</Fact>
        <Fact name="Started">
          <time dateTime={trial.created_at}>{formatDate(trial.created_at)}</time>
        </Fact>
        <Fact name={isActive(trial) ? "Time so far" : "Time taken"}>
          {trial.duration_ms === null ? "Unknown" : formatDuration(trial.duration_ms)}
        </Fact>
        <Fact name={trial.cost ? "Actual cost" : "Cost"}>
          {formatCost(trial.cost)}
          {unknownCosts && ". Some costs are unknown."}
        </Fact>
        {trial.cost && <Fact name="Estimated before the start">{foreseen(trial.cost)}</Fact>}
        <Fact name="Reusing earlier arguments">
          {trial.recovery_allowed ? "Allowed for this trial" : "Not allowed for this trial"}
        </Fact>
        <Fact name="Case and prompt version">
          <code>{trial.snapshot_hash.slice(0, 12)}</code>
        </Fact>
        <Fact name="Trial ID">
          <code>{trial.id}</code>
        </Fact>
      </dl>
    </section>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}
