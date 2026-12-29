import { useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, isSignedOut } from "../api";
import { CaseDrawer } from "../case/CaseDrawer";
import {
  formatCost,
  formatDate,
  formatDuration,
  formatExactCost,
  formatUtc,
  UNCONFIRMED,
} from "../format";
import { foreseen } from "../results/CallDetails";
import { trialParts } from "../results/trialParts";
import { TrialStatus, TrialView } from "../results/TrialView";
import { Link } from "../router";
import { SessionEnd } from "../session/session";
import { Button } from "../ui/Button";
import { SectionNav } from "../ui/SectionNav";
import { StatusMessage } from "../ui/StatusMessage";
import { AfterTrial } from "./AfterTrial";
import { isActive, loadTrial, versionName, type StoredTrial } from "./trials";
import "./trials.css";
import { YourJudgment } from "./YourJudgment";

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
  const [showsCase, setShowsCase] = useState(false);
  const casePosition = useRef(0);
  const arrival = window.history.state as { redirected?: boolean; rerun?: boolean } | null;
  const title = trial?.case_title;
  useEffect(() => {
    if (title) document.title = `${title} – Tribunal`;
  }, [title]);
  const openCase = () => setShowsCase(true);
  const tag = trial?.simulated ? "Simulated" : undefined;

  return (
    <section className="page trial" aria-labelledby="trial-title">
      <div className="trial-heading">
        <h2 id="trial-title">{title ?? "Trial"}</h2>
        {trial && <span className={tag ? "tag" : "tag tag-live"}>{tag ?? "Live"}</span>}
      </div>
      {!trial && problem === null && (
        <StatusMessage kind="loading">Loading the trial…</StatusMessage>
      )}
      {!trial && problem === "unreachable" && (
        <StatusMessage kind="error">
          The trial couldn’t be loaded. Trying again every few seconds.
        </StatusMessage>
      )}
      {!trial && problem === "missing" && (
        <>
          <StatusMessage kind="error">There’s no trial here that you can open.</StatusMessage>
          <p className="page-link">
            <Link href="/trials">Your trials</Link>
          </p>
        </>
      )}
      {trial && (
        <>
          <p className="page-lead">{versionName(trial.mode)}</p>
          {arrival?.rerun && (
            <StatusMessage kind="success">
              This is a new trial with the same setup. The earlier one hasn’t changed.
            </StatusMessage>
          )}
          {arrival?.redirected && isActive(trial) && (
            <StatusMessage kind="waiting">
              You already have this trial in progress, so no new one was started.
            </StatusMessage>
          )}
          {problem && (
            <StatusMessage kind="error">
              This page isn’t up to date, because the server can’t be reached. The trial goes on
              without it. Trying again every few seconds.
            </StatusMessage>
          )}
          <TrialStatus trial={trial} />
          <Overview trial={trial} />
          {trial.simulated && (
            <p className="sample-notice">
              A fake model wrote this placeholder text. No AI was used, and the verdicts mean
              nothing about the case.
            </p>
          )}
          {!isActive(trial) && (
            <SectionNav
              label="Parts of this trial"
              sections={[...trialParts, { id: "after-trial", name: "Export and rerun" }]}
              action={
                <Button kind="secondary" onClick={openCase}>
                  View case record
                </Button>
              }
            />
          )}
          <TrialView
            trial={trial}
            tag={tag}
            onShowCase={openCase}
            judgment={<YourJudgment trial={trial} />}
            facts={<TrialFacts trial={trial} />}
          />
          {!isActive(trial) && <AfterTrial trial={trial} />}
          {showsCase && (
            <CaseDrawer trialId={id} onClose={() => setShowsCase(false)} position={casePosition} />
          )}
        </>
      )}
    </section>
  );
}

/** What someone needs to know before reading: when it was, how far it got and what it cost. */
function Overview({ trial }: { trial: StoredTrial }) {
  const done = trial.roles.filter((role) => role.output).length;
  const unknown = trial.roles
    .flatMap((role) => role.attempts)
    .filter((attempt) => attempt.cost && attempt.cost.usd === null).length;
  return (
    <section aria-label="About this trial">
    <dl className="overview">
      <Fact name="Started">
        <time dateTime={trial.created_at}>{formatDate(trial.created_at)}</time>
      </Fact>
      <Fact name={isActive(trial) ? "Time so far" : "Time taken"}>
        {trial.duration_ms === null ? "Unknown" : formatDuration(trial.duration_ms)}
      </Fact>
      <Fact name="Participants with a result">
        {done} of {trial.roles.length}
      </Fact>
      <Fact name={trial.cost ? "Actual cost" : "Cost"}>
        {formatCost(trial.cost)}
        {trial.cost && (
          <span className="fact-note">
            {trial.cost.complete ? "How much the model providers reported charging." : unconfirmed(unknown)}
          </span>
        )}
      </Fact>
      {!trial.simulated && trial.identity === "verified" && (
        <Fact name="Source of the results">Every model and provider is confirmed</Fact>
      )}
    </dl>
    </section>
  );
}

const unconfirmed = (calls: number) =>
  calls > 0 ? `${UNCONFIRMED}: ${calls} ${calls === 1 ? "call" : "calls"}.` : `${UNCONFIRMED}.`;

function TrialFacts({ trial }: { trial: StoredTrial }) {
  return (
    <dl className="facts">
      <Fact name="Trial ID">
        <code>{trial.id}</code>
      </Fact>
      <Fact name="Snapshot of the case and prompts">
        <code>{trial.snapshot_hash}</code>
      </Fact>
      <Fact name="List of approved models">{trial.allowlist_version}</Fact>
      <Fact name="Started">{formatUtc(trial.created_at)}</Fact>
      {trial.finished_at && <Fact name="Finished">{formatUtc(trial.finished_at)}</Fact>}
      {trial.cost && <Fact name="Actual cost">{formatExactCost(trial.cost)}</Fact>}
      {trial.cost && <Fact name="Estimated before the start">{foreseen(trial.cost)}</Fact>}
      <Fact name="Reusing earlier arguments">
        {trial.recovery_allowed ? "Allowed for this trial" : "Not allowed for this trial"}
      </Fact>
    </dl>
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
