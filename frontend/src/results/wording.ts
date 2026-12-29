import type { StatusKind } from "../ui/StatusMessage";
import type { Attempt, RoleResult, Trial } from "./trial";

type State = { kind: StatusKind; text: string };

export const isRunning = (trial: Pick<Trial, "status">) =>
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

const START_AGAIN = "You can start a new trial.";
const WAIT = "This is usually temporary. Wait a few minutes and start a new trial, or choose another model.";
const ASK = "A new trial won’t help until the person who runs this app has solved this.";

/** What happened, what it means for the results, and what the reviewer can do. */
function failureReason(trial: Trial): string {
  const kept = trial.roles.some((role) => role.output) ? "The results so far are kept below. " : "";
  switch (trial.error_category) {
    case "interrupted":
      return `The app stopped before it finished. ${kept}${START_AGAIN}`;
    case "case_changed":
      return `The case files changed before it started, so nobody was asked. ${START_AGAIN}`;
    case "storage_failed":
      return `A result couldn’t be saved, so the trial was stopped. ${kept}Wait a few minutes and start a new trial.`;
    case "deadline_passed":
      return `It took too long, so nobody else was asked. ${kept}The models may be slow at the moment. Start a new trial later, or choose another model.`;
    case "budget_refused":
      return `The budget didn’t cover the next call, so nobody else was asked. ${kept}Only the person who runs this app can change the budget.`;
  }
  return roleFailure(trial);
}

function roleFailure(trial: Trial): string {
  const missing = trial.roles.filter((role) => !role.output && !wasNeverAsked(role));
  const isAdvocate = missing.some((role) => role.kind === "advocate");
  const { cause, next } = commonCause(missing, countOf(missing.length, isAdvocate));
  const others = trial.roles.some((role) => role.output)
    ? "The other results are kept below. "
    : "";
  return isAdvocate
    ? `${cause} The judges weren’t asked. ${others}${next}`
    : `${cause} This is not a complete set of verdicts. ${others}${next}`;
}

function countOf(number: number, isAdvocate: boolean): string {
  const words = ["no", "one", "two", "three", "four"];
  return `${words[number]} ${isAdvocate ? "advocate" : "judge"}${number === 1 ? "" : "s"}`;
}

/** The problem that all of these roles had in the end, or a general one if they differ. */
function commonCause(roles: RoleResult[], who: string): { cause: string; next: string } {
  const last = roles.map((role) => role.attempts.filter(wasSent).at(-1));
  if (last.some((attempt) => attempt?.status === "uncertain")) {
    return {
      cause: `It isn’t known what happened to a call, so ${who} gave no result. That call may still have been charged.`,
      next: "You can start a new trial, which is charged separately.",
    };
  }
  const problems = new Set(last.map((attempt) => attempt && problemOf(attempt)));
  switch (problems.size === 1 ? [...problems][0] : undefined) {
    case "busy":
      return { cause: `The model service was too busy, so ${who} couldn’t answer.`, next: WAIT };
    case "account_limit":
      return {
        cause: `The model service reached a limit of this app’s account, so ${who} couldn’t answer.`,
        next: "Wait before you start a new trial. If it happens again, tell the person who runs this app.",
      };
    case "provider_unavailable":
      return { cause: `The model service wasn’t available, so ${who} couldn’t answer.`, next: WAIT };
    case "authentication_failed":
      return {
        cause: `The model service didn’t accept this app’s access, so ${who} couldn’t answer.`,
        next: ASK,
      };
    case "insufficient_credits":
      return {
        cause: `This app’s account has no credit left at the model service, so ${who} couldn’t answer.`,
        next: ASK,
      };
    case "invalid_output":
    case "invalid_json":
    case "truncated":
      return {
        cause: `The replies of ${who} couldn’t be used.`,
        next: "Start a new trial, or choose another model.",
      };
    default:
      return {
        cause: `There is no usable reply from ${who}.`,
        next: "Start a new trial, or choose another model.",
      };
  }
}

function problemOf({ error, rate_limit_reason }: Attempt): string | undefined {
  if (error?.category !== "rate_limited") return error?.category;
  return isAccountLimit(rate_limit_reason) ? "account_limit" : "busy";
}

const isAccountLimit = (reason: Attempt["rate_limit_reason"]) =>
  reason === "account" || reason === "new_account";

/** Whether a call was recorded but never sent, because the trial's time was up. */
const wasNotSent = (attempt: Attempt) => attempt.error?.category === "not_sent";
export const wasSent = (attempt: Attempt) => !wasNotSent(attempt);

/** Whether a role has attempts on record, although nobody was ever asked. */
const wasNeverAsked = ({ status, attempts }: RoleResult) =>
  status === "pending" || (attempts.length > 0 && attempts.every(wasNotSent));

/** The problems after which the server asks once more. */
const REPEATED = new Set([
  "rate_limited",
  "provider_unavailable",
  "model_error",
  "invalid_output",
  "invalid_json",
]);

/** The server records a failed attempt first, and only then waits to ask again. */
const waitsForRetry = (role: RoleResult, trial: Trial) =>
  isRunning(trial) &&
  role.status === "failed" &&
  role.attempts.length === 1 &&
  REPEATED.has(role.attempts[0]!.error?.category ?? "");

/** Whether it is this role's stage, but its model is still answering somebody else. */
export const waitsForTurn = ({ status, kind }: RoleResult, trial: Trial) =>
  status === "pending" &&
  trial.status === (kind === "judge" ? "running_judges" : "running_advocates");

export function roleState(role: RoleResult, trial: Trial): State {
  const attempts = role.attempts.filter((attempt) => !wasNotSent(attempt)).length;
  if (role.status === "failed" && wasNeverAsked(role)) {
    return { kind: "skipped", text: "Not asked" };
  }
  if (waitsForRetry(role, trial)) {
    const busy = role.attempts[0]!.error?.category === "rate_limited";
    const reason = busy ? ". The service was busy" : "";
    return { kind: "waiting", text: `Waiting to retry${reason}` };
  }
  switch (role.status) {
    case "pending":
      if (!isRunning(trial)) return { kind: "skipped", text: "Not asked" };
      if (waitsForTurn(role, trial)) return { kind: "waiting", text: "Waiting for its turn" };
      return {
        kind: "waiting",
        text: role.kind === "judge" ? "Waiting for the arguments" : "Waiting to start",
      };
    case "running":
      return {
        kind: "loading",
        text: attempts > 1 ? `Generating response, attempt ${attempts} of 2` : "Generating response",
      };
    case "succeeded":
      return { kind: "success", text: attempts > 1 ? `Completed on attempt ${attempts}` : "Completed" };
    case "recovered":
      return { kind: "reused", text: "Reused from an earlier trial" };
    case "failed":
      return { kind: "error", text: attempts > 1 ? `Failed after ${attempts} attempts` : "Failed" };
    case "uncertain":
      return { kind: "unknown", text: "Outcome unknown" };
  }
}

/** One short line beside a verdict, or nothing if everything went as usual. */
export function outcomeNote(role: RoleResult): string {
  if (role.identity === "unverified" || role.identity === "conflicting") {
    return "Source not confirmed";
  }
  if (role.status !== "succeeded") return "";
  const asked = role.attempts.filter((attempt) => !wasNotSent(attempt)).length;
  return asked > 1 ? `Answered on attempt ${asked}` : "";
}

/** Why there is no argument or judgment to show. */
export function missingResult(role: RoleResult, trial: Trial): string {
  const result = role.kind === "judge" ? "judgment" : "argument";
  if (role.status === "uncertain") return `No ${result} was received.`;
  if (!isRunning(trial)) {
    return wasNeverAsked(role)
      ? `No ${result}. The trial stopped before this participant was asked.`
      : `No ${result}. This participant didn’t give a usable reply.`;
  }
  if (role.status !== "pending") return `No ${result} yet.`;
  if (waitsForTurn(role, trial)) return "Waiting for its turn.";
  return role.kind === "judge" ? "Waiting for all four arguments." : "Waiting to start.";
}

/** Why it isn't certain who gave a result, or null if there is nothing to explain. */
export function sourceDoubt({ identity }: RoleResult): string | null {
  if (identity === "unverified") {
    return "It isn’t confirmed which model and provider answered.";
  }
  if (identity === "conflicting") {
    return "Later information shows that this didn’t come from the chosen model and provider.";
  }
  return null;
}

/** Explains an attempt that gave no result, or returns null if there is nothing to explain. */
export function attemptProblem(attempt: Attempt): string | null {
  if (!attempt.error) return null;
  const { category, issues } = attempt.error;
  if (wasNotSent(attempt)) {
    return `Attempt ${attempt.number} wasn’t sent, because too little time was left. It cost nothing.`;
  }
  if (attempt.status === "uncertain") {
    return (
      `Attempt ${attempt.number} has an unknown outcome. ${unknownReason(category)} ` +
      "It may still have been charged, so it wasn’t repeated."
    );
  }
  const reason = isAccountLimit(attempt.rate_limit_reason)
    ? "This app’s account reached a limit of the model service."
    : failedReason(category, issues.length);
  return `Attempt ${attempt.number} failed. ${reason}`;
}

function failedReason(category: string, problems: number): string {
  switch (category) {
    case "invalid_output":
      return `The reply wasn’t in the required format (${problems === 1 ? "1 problem" : `${problems} problems`}).`;
    case "invalid_json":
      return "The reply wasn’t readable as data.";
    case "truncated":
      return "The reply reached its length limit before it was complete.";
    case "rate_limited":
      return "The model service was busy with too many requests.";
    case "provider_unavailable":
      return "The model service wasn’t available.";
    case "authentication_failed":
      return "The model service didn’t accept this app’s access.";
    case "insufficient_credits":
      return "The account at the model service has no credit left.";
    case "request_rejected":
      return "The model service didn’t accept the request.";
    case "content_refused":
      return "The model or its provider declined to answer.";
    case "wrong_model":
      return "A different model answered, so its reply wasn’t used.";
    case "wrong_provider":
      return "A different provider answered, so its reply wasn’t used.";
    default:
      return "The model service refused the request or reported an error.";
  }
}

function unknownReason(category: string): string {
  switch (category) {
    case "timeout":
      return "No reply arrived in time.";
    case "interrupted":
      return "The app stopped during this call.";
    case "outcome_unknown":
      return "The connection was lost after the request was sent.";
    case "provider_error":
      return "The model service reported an error after it may have started the reply.";
    default:
      return "Something went wrong after the request was sent.";
  }
}
