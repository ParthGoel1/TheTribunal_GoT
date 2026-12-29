import { useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, isSignedOut } from "../api";
import { formatCost, formatDate, formatDuration, formatPrecisely, UNCONFIRMED } from "../format";
import { modelName } from "../models";
import { Link } from "../router";
import { SessionEnd } from "../session/session";
import { Button } from "../ui/Button";
import { ButtonLink } from "../ui/ButtonLink";
import { StatusIcon, StatusMessage, type StatusKind } from "../ui/StatusMessage";
import { useRequest } from "../useRequest";
import { isActive, loadTrials, versionName, type TrialEntry, type TrialPageData } from "./trials";
import "./trials.css";

const loadNewest = (signal: AbortSignal) => loadTrials(null, signal);

export function TrialHistory() {
  const { state, retry, container } = useRequest<TrialPageData, HTMLElement>(loadNewest);
  return (
    <section className="page" tabIndex={-1} ref={container} aria-labelledby="history-title">
      <h2 id="history-title">Your trials</h2>
      {state.status === "loading" && (
        <StatusMessage kind="loading">Loading your trials…</StatusMessage>
      )}
      {state.status === "error" && (
        <>
          <StatusMessage kind="error">
            {state.error instanceof ApiError && state.error.code === "storage_unavailable"
              ? "Trial storage is unavailable, so your trials can’t be shown. They aren’t lost."
              : "Your trials couldn’t be loaded. Check your connection, then try again."}
          </StatusMessage>
          <Button onClick={retry}>Try again</Button>
        </>
      )}
      {state.status === "ready" && <Entries first={state.data} />}
    </section>
  );
}

function Entries({ first }: { first: TrialPageData }) {
  const [page, setPage] = useState(first);
  const [older, setOlder] = useState<"idle" | "loading" | "failed">("idle");
  const [firstNew, setFirstNew] = useState<number | null>(null);
  const [chosen, setChosen] = useState<TrialEntry[]>([]);
  const [offersAll, setOffersAll] = useState(false);
  const list = useRef<HTMLUListElement>(null);
  const request = useRef<AbortController>(null);
  const endSession = useContext(SessionEnd);
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    // The button may be gone now, so continue at the first trial that was added.
    if (firstNew !== null) list.current?.querySelectorAll("a")[firstNew]?.focus();
  }, [firstNew]);

  if (page.trials.length === 0) {
    return (
      <p className="page-link">
        You haven’t started a trial yet. <Link href="/new-trial">Configure a trial</Link>
      </p>
    );
  }

  const showOlder = async () => {
    if (older === "loading") return;
    const controller = new AbortController();
    request.current = controller;
    setOlder("loading");
    try {
      const next = await loadTrials(page.next, controller.signal);
      if (controller.signal.aborted) return;
      setPage({ trials: [...page.trials, ...next.trials], next: next.next });
      setFirstNew(page.trials.length);
      setOlder("idle");
    } catch (error) {
      if (controller.signal.aborted) return;
      if (isSignedOut(error)) endSession();
      else setOlder("failed");
    }
  };

  const isCompleted = ({ status }: TrialEntry) => status.startsWith("completed");
  const isOffered = (trial: TrialEntry) =>
    isCompleted(trial) && (offersAll || trial.clean_experiment);
  const choose = (trial: TrialEntry) =>
    setChosen(
      chosen.some(({ id }) => id === trial.id)
        ? chosen.filter(({ id }) => id !== trial.id)
        : [...chosen, trial],
    );
  // With fewer than two there is nothing to choose, but older trials could still be loaded.
  const canCompare = page.trials.filter(isCompleted).length > 1;

  return (
    <>
      <ComparisonChoice
        chosen={chosen}
        possible={canCompare}
        offersAll={offersAll}
        onOfferAll={
          page.trials.some((trial) => isCompleted(trial) && !trial.clean_experiment)
            ? () => {
                setChosen(offersAll ? chosen.filter((trial) => trial.clean_experiment) : chosen);
                setOffersAll(!offersAll);
              }
            : undefined
        }
      />
      <ul className="docket" ref={list}>
        {page.trials.map((trial) => (
          <Entry
            key={trial.id}
            trial={trial}
            choice={
              canCompare &&
              isOffered(trial) && <Choice trial={trial} chosen={chosen} onChoose={choose} />
            }
          />
        ))}
      </ul>
      {older === "loading" && <StatusMessage kind="loading">Loading older trials…</StatusMessage>}
      {older === "failed" && (
        <StatusMessage kind="error">
          Older trials couldn’t be loaded. Check your connection, then try again.
        </StatusMessage>
      )}
      {page.next && (
        <Button kind="secondary" onClick={() => void showOlder()}>
          Show older trials
        </Button>
      )}
    </>
  );
}

type ComparisonChoiceProps = {
  chosen: TrialEntry[];
  possible: boolean;
  offersAll: boolean;
  /** Missing if every completed trial is offered anyway. */
  onOfferAll?: () => void;
};

/** Stays in reach while the list scrolls, and says what is still missing. */
function ComparisonChoice({ chosen, possible, offersAll, onOfferAll }: ComparisonChoiceProps) {
  const [first, second] = chosen;
  if (!possible) {
    return (
      <p className="page-lead">
        Once you have two completed trials, you can compare them here side by side.
      </p>
    );
  }
  return (
    <section className="compare-choice" aria-label="Compare trials">
      <div>
        <p role="status">
          {!first && "To compare two completed trials, choose them in the list."}
          {first &&
            !second &&
            `1 trial chosen. Choose one more. A ${
              first.simulated ? "simulated" : "live"
            } trial can be compared only with another ${first.simulated ? "simulated" : "live"} trial.`}
          {second && "2 trials chosen. Clear one to choose another."}
        </p>
        {onOfferAll && (
          <label>
            <input type="checkbox" checked={offersAll} onChange={onOfferAll} />
            Also offer trials with reused arguments or an unconfirmed source
          </label>
        )}
      </div>
      {first && second && (
        <ButtonLink href={`/trials/compare/${first.id}/${second.id}`}>
          Compare these two trials
        </ButtonLink>
      )}
    </section>
  );
}

type ChoiceProps = {
  trial: TrialEntry;
  chosen: TrialEntry[];
  onChoose: (trial: TrialEntry) => void;
};

function Choice({ trial, chosen, onChoose }: ChoiceProps) {
  const isChosen = chosen.some(({ id }) => id === trial.id);
  const fits = chosen.length < 2 && chosen.every(({ simulated }) => simulated === trial.simulated);
  return (
    <label className="docket-choice">
      <input
        type="checkbox"
        checked={isChosen}
        disabled={!isChosen && !fits}
        onChange={() => onChoose(trial)}
      />
      <span>
        Compare{" "}
        <span className="visually-hidden">trial of {formatPrecisely(trial.created_at)}</span>
      </span>
    </label>
  );
}

function Entry({ trial, choice }: { trial: TrialEntry; choice: ReactNode }) {
  const { kind, text } = outcome(trial);
  const [onlyModel, ...others] = trial.models;
  return (
    <li>
      <div className="docket-main">
        <h3>{trial.case_title}</h3>
        <p>{versionName(trial.mode)}</p>
        <div className="docket-state">
          <p>
            <StatusIcon kind={kind} />
            <span>{text}</span>
          </p>
          {trial.judged && (
            <p>
              <StatusIcon kind="success" />
              <span>Judgment recorded</span>
            </p>
          )}
          <span className={trial.simulated ? "tag" : "tag tag-live"}>
            {trial.simulated ? "Simulated" : "Live"}
          </span>
        </div>
      </div>
      <dl>
        <Fact name="Started">
          <time dateTime={trial.created_at}>{formatDate(trial.created_at)}</time>
        </Fact>
        <Fact name={isActive(trial) ? "Time so far" : "Time taken"}>
          {trial.duration_ms === null ? "Unknown" : formatDuration(trial.duration_ms)}
        </Fact>
        <Fact name={others.length > 0 ? "Models" : "Model"}>
          {others.length > 0 ? `${trial.models.length} different models` : (onlyModel ? modelName(onlyModel) : "Unknown")}
        </Fact>
        <Fact name="Cost">
          {formatCost(trial.cost)}
          {trial.cost && !trial.cost.complete && `. ${UNCONFIRMED}.`}
        </Fact>
      </dl>
      <div className="docket-actions">
        <ButtonLink
          kind="secondary"
          href={`/trials/${trial.id}`}
          aria-label={`View trial of ${formatPrecisely(trial.created_at)}`}
        >
          View trial
        </ButtonLink>
        {choice}
      </div>
    </li>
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

function outcome(trial: TrialEntry): { kind: StatusKind; text: string } {
  switch (trial.status) {
    case "completed":
      return { kind: "success", text: "Complete" };
    case "completed_recovered": {
      const reused = trial.reused_arguments;
      return {
        kind: "reused",
        text: `Recovered: ${reused} reused ${reused === 1 ? "argument" : "arguments"}`,
      };
    }
    case "failed":
      return {
        kind: "error",
        text: trial.error_category === "interrupted" ? "Failed: interrupted" : "Failed",
      };
    default:
      return { kind: "loading", text: "In progress" };
  }
}
