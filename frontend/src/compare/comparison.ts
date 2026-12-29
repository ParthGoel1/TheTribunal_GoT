import type { RoleResult, Trial } from "../results/trial";
import { count } from "../results/CallDetails";
import { wasSent } from "../results/wording";
import { roleNames } from "../setup/roles";
import { isActive, loadTrial, type StoredTrial } from "../trials/trials";

/** In the order of their start, whichever was chosen first. */
export type Pair = { earlier: StoredTrial; later: StoredTrial };

/** Two trials that can be read but not compared. The message says why. */
export class NotComparable extends Error {}

/** Reads two saved trials. The server checks for each one that it belongs to the reviewer. */
export async function loadPair(ids: [string, string], signal: AbortSignal): Promise<Pair> {
  if (ids[0] === ids[1]) throw new NotComparable("Choose two different trials to compare.");
  const [one, other] = await Promise.all([loadTrial(ids[0], signal), loadTrial(ids[1], signal)]);
  if ([one, other].some((trial) => isActive(trial) || trial.status === "failed")) {
    throw new NotComparable("Only completed trials can be compared.");
  }
  if (one.simulated !== other.simulated) {
    throw new NotComparable(
      "A simulated trial can’t be compared with a live one, because no AI wrote its texts.",
    );
  }
  const inOrder = Date.parse(one.created_at) <= Date.parse(other.created_at);
  return inOrder ? { earlier: one, later: other } : { earlier: other, later: one };
}

const parts = [
  {
    part: "case",
    different: "The trials used different versions of the case.",
    unknown: "One of the trials doesn’t say which version of the case was used.",
  },
  {
    part: "prompts",
    different: "The prompts were different, so the participants had different instructions.",
    unknown: "One of the trials doesn’t say which prompts were used.",
  },
  {
    part: "output_format",
    different: "The required form of the answers was different.",
    unknown: "One of the trials doesn’t say which form of the answers was required.",
  },
  {
    part: "settings",
    different: "The model settings were different, for example length limits.",
    unknown: "One of the trials doesn’t say which settings were used.",
  },
] as const;

/** Everything that makes the two trials harder to compare. Empty if nothing is known to. */
export function limits({ earlier, later }: Pair): string[] {
  const notes: string[] = [];
  for (const { part, different, unknown } of parts) {
    const [one, other] = [earlier.versions[part], later.versions[part]];
    if (!one || !other) notes.push(unknown);
    else if (one !== other) notes.push(different);
  }
  const asked = askedDifferently({ earlier, later });
  if (asked.length > 0) {
    notes.push(`The same model was asked with different settings for ${asked.join(", ")}.`);
  }
  if (earlier.allowlist_version !== later.allowlist_version) {
    notes.push(
      "The lists of approved models were different versions, so prices or details of a model may have changed.",
    );
  }
  for (const [name, trial] of [["earlier", earlier], ["later", later]] as const) {
    const reused = reusedRoles(trial).length;
    if (reused > 0) {
      const what = reused === 1 ? "an argument" : `${reused} arguments`;
      notes.push(`The ${name} trial reused ${what}, so not all of its results are fresh.`);
    }
    if (trial.identity === "unverified") {
      notes.push(`It isn’t certain which models gave every result of the ${name} trial.`);
    }
    if (trial.cost && !trial.cost.complete) {
      notes.push(`The cost of the ${name} trial isn’t completely known.`);
    }
  }
  return notes;
}

/** Whether both trials are known to have had the same case, prompts, format and settings. */
export const sameConditions = ({ earlier, later }: Pair) =>
  parts.every(({ part }) => {
    const version = earlier.versions[part];
    return Boolean(version) && version === later.versions[part];
  });

/** Whether calls were sent at other times. That changes nothing that anyone was asked. */
export const schedulesDiffer = ({ earlier, later }: Pair) =>
  fingerprint({ ...earlier.schedule, ...limitsOf(earlier) }) !==
  fingerprint({ ...later.schedule, ...limitsOf(later) });

const limitsOf = ({ schedule }: StoredTrial) => ({
  parallel_calls_by_model: fingerprint(schedule.parallel_calls_by_model),
});

export function callsAtOnce({ schedule }: StoredTrial): string {
  if (schedule.parallel_calls === null) return "Not recorded";
  const lower = Object.entries(schedule.parallel_calls_by_model);
  const exceptions = lower.map(([model, limit]) => `, but ${limit} for ${model}`).join("");
  return `Up to ${schedule.parallel_calls}${exceptions}`;
}

export const busyWait = ({ schedule }: StoredTrial) =>
  schedule.busy_wait_seconds === null ? "Not recorded" : `${schedule.busy_wait_seconds} seconds`;

function askedDifferently({ earlier, later }: Pair): string[] {
  return earlier.roles.flatMap((role, index) => {
    const other = later.roles[index]!;
    const [one, two] = [role, other].map(({ attempts }) => attempts.at(-1)?.requested_settings);
    const differs = one && two && fingerprint(one) !== fingerprint(two);
    return role.model === other.model && differs ? [roleNames[role.role_id]!] : [];
  });
}

const fingerprint = (settings: object) =>
  JSON.stringify(Object.entries(settings).sort(([a], [b]) => a.localeCompare(b)));

const names = (roles: RoleResult[]) => roles.map((role) => roleNames[role.role_id]!);
export const reusedRoles = (trial: Trial) =>
  names(trial.roles.filter((role) => role.status === "recovered"));
export const repeatedRoles = (trial: Trial) =>
  names(trial.roles.filter((role) => role.attempts.filter(wasSent).length > 1));

/** Adds up what the calls reported. Reasoning is already part of what was written. */
export function trialTokens(trial: StoredTrial): string {
  const sent = trial.roles.flatMap((role) => role.attempts).filter(wasSent);
  const known = sent.filter((call) => call.input_tokens != null && call.output_tokens != null);
  if (known.length === 0) return "Not recorded";
  const sum = (field: "input_tokens" | "output_tokens" | "reasoning_tokens") =>
    known.reduce((total, call) => total + (call[field] ?? 0), 0);
  const reasoning = sum("reasoning_tokens");
  return (
    `${known.length < sent.length ? "At least " : ""}${count(sum("input_tokens"))} read, ` +
    `${count(sum("output_tokens"))} written` +
    (reasoning > 0 ? ` (${count(reasoning)} of them for reasoning)` : "")
  );
}
