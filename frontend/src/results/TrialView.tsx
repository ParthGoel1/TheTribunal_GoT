import type { ReactNode } from "react";
import "./results.css";
import { Arguments } from "./Arguments";
import { ExecutionDetails } from "./ExecutionDetails";
import { Judgments } from "./Judgments";
import { RunningTrial } from "./RunningTrial";
import type { Trial } from "./trial";
import { StatusMessage } from "../ui/StatusMessage";
import { isRunning, trialState } from "./wording";

/** The state of a trial in words. It stays in place while the trial moves on, so it is announced. */
export function TrialStatus({ trial }: { trial: Trial }) {
  const { kind, text } = trialState(trial);
  return (
    <div className="trial-status">
      <StatusMessage kind={kind}>{text}</StatusMessage>
      {trial.identity === "unverified" && (
        <StatusMessage kind="unknown">
          This isn’t a verified experiment: it isn’t certain who gave every result. Comparisons
          leave it out unless you ask for it. The texts below say which results are affected.
        </StatusMessage>
      )}
    </div>
  );
}

type TrialViewProps = {
  trial: Trial;
  /** Marks every result, for example as a sample. */
  tag?: string;
  /** Opens the case that this trial was about. Samples have none. */
  onShowCase?: () => void;
  /** Where the person decides. It comes after everything the AI wrote. */
  judgment?: ReactNode;
  /** Facts about the whole trial for the execution details. */
  facts?: ReactNode;
};

/** One trial in any state: its progress while it runs, and otherwise everything it produced. */
export function TrialView({ trial, tag, onShowCase, judgment, facts }: TrialViewProps) {
  if (isRunning(trial)) return <RunningTrial trial={trial} tag={tag} onShowCase={onShowCase} />;
  return (
    <>
      <Judgments trial={trial} tag={tag} />
      <Arguments trial={trial} tag={tag} onShowCase={onShowCase} />
      {judgment}
      <ExecutionDetails trial={trial}>{facts}</ExecutionDetails>
    </>
  );
}
