import type { StatusKind } from "../ui/StatusMessage";
import type { Attempt, RoleResult, Trial } from "./trial";

type State = { kind: StatusKind; text: string };

const isRunning = (trial: Trial) =>
  trial.status === "queued" ||
  trial.status === "running_advocates" ||
  trial.status === "running_judges";

export function trialState(trial: Trial): State {
  const reused = trial.roles.filter((role) => role.status === "recovered").length;
  switch (trial.status) {
    case "queued":
      return { kind: "waiting", text: "This trial is waiting to start." };
    case "running_advocates":
      return {
        kind: "loading",
        text: "The advocates are preparing their arguments. The judges start when all four are ready.",
      };
    case "running_judges":
      return { kind: "loading", text: "The judges are working, each one alone." };
    case "completed":
      return { kind: "success", text: "Trial complete. All seven participants gave a result." };
    case "completed_recovered":
      return {
        kind: "reused",
        text:
          `Recovered trial. ${reused === 1 ? "1 argument comes" : `${reused} arguments come`} ` +
          "from an earlier trial, so these results aren’t all fresh.",
      };
    case "failed":
      return { kind: "error", text: `Trial failed. ${failureReason(trial)}` };
  }
}

function failureReason(trial: Trial): string {
  if (trial.error_category === "interrupted") {
    return "The app stopped before it finished. Results saved before that are kept below.";
  }
  if (trial.error_category === "case_changed") {
    return "The case files changed before it started, so nobody was asked.";
  }
  if (trial.roles.some((role) => role.kind === "advocate" && !role.output)) {
    return "An argument is missing, so the judges weren’t asked. The other results are kept below.";
  }
  return "A judgment is missing, so this is not a complete set of verdicts.";
}

export function roleState(role: RoleResult, trial: Trial): State {
  const attempts = role.attempts.length;
  switch (role.status) {
    case "pending":
      return isRunning(trial)
        ? { kind: "waiting", text: "Waiting" }
        : { kind: "skipped", text: "Not asked" };
    case "running":
      return {
        kind: "loading",
        text: attempts > 1 ? `Trying again, attempt ${attempts} of 2` : "Working",
      };
    case "succeeded":
      return { kind: "success", text: attempts > 1 ? `Done on attempt ${attempts}` : "Done" };
    case "recovered":
      return { kind: "reused", text: "Reused from an earlier trial" };
    case "failed":
      return { kind: "error", text: attempts > 1 ? `Failed after ${attempts} attempts` : "Failed" };
    case "uncertain":
      return { kind: "unknown", text: "Outcome unknown" };
  }
}

/** Why a card has no argument or judgment to show. */
export function missingResult(role: RoleResult, trial: Trial): string {
  const result = role.kind === "judge" ? "judgment" : "argument";
  if (role.status === "uncertain") return `No ${result} was received.`;
  if (!isRunning(trial)) {
    return role.status === "pending"
      ? `No ${result}. The trial stopped before this participant was asked.`
      : `No ${result}. This participant didn’t give a usable reply.`;
  }
  if (role.status !== "pending") return `No ${result} yet.`;
  return role.kind === "judge" ? "Waiting for all four arguments." : "Waiting to start.";
}

/** Explains an attempt that gave no result, or returns null if there is nothing to explain. */
export function attemptProblem(attempt: Attempt): string | null {
  if (!attempt.error) return null;
  const { category, issues } = attempt.error;
  if (attempt.status === "uncertain") {
    return (
      `Attempt ${attempt.number} has an unknown outcome. ${unknownReason(category)} ` +
      "It may still have been charged, so it wasn’t repeated."
    );
  }
  const reason =
    category === "invalid_output"
      ? "The reply wasn’t in the required format" +
        ` (${issues.length === 1 ? "1 problem" : `${issues.length} problems`}).`
      : "The model service refused the request or reported an error.";
  return `Attempt ${attempt.number} failed. ${reason}`;
}

function unknownReason(category: string): string {
  switch (category) {
    case "timeout":
      return "No reply arrived in time.";
    case "interrupted":
      return "The app stopped during this call.";
    case "outcome_unknown":
      return "The connection was lost after the request was sent.";
    default:
      return "Something went wrong after the request was sent.";
  }
}
