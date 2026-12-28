import { callApi } from "../api";
import { isConsistent, type Trial } from "../results/trial";
import type { Assignments, Mode } from "../setup/configuration";

type Facts = {
  id: string;
  mode: Mode;
  /** True if a fake model wrote every result. */
  simulated: boolean;
  status: Trial["status"];
  error_category: string | null;
  created_at: string;
  finished_at: string | null;
  /** The time so far while the trial runs. Null if it is unknown. */
  duration_ms: number | null;
  /** Null for a simulated trial, because nothing was bought. */
  cost: {
    known_usd: string;
    complete: boolean;
    /** Calculated before the start. Null for older trials. */
    estimated_usd: string | null;
    maximum_usd: string | null;
  } | null;
};

export type TrialEntry = Facts & { reused_arguments: number };
export type StoredTrial = Trial &
  Facts & { allowlist_version: string; snapshot_hash: string; recovery_allowed: boolean };
export type TrialPageData = { trials: TrialEntry[]; next: string | null };

export const versionNames: Record<Mode, string> = {
  single_model: "Version 1: one model",
  seven_models: "Version 2: seven different models",
};

export const isActive = ({ status }: Pick<Trial, "status">) =>
  status === "queued" || status === "running_advocates" || status === "running_judges";

/** Reads a stored trial. This never calls a model. */
export async function loadTrial(id: string, signal: AbortSignal): Promise<StoredTrial> {
  const path = `/api/trials/${encodeURIComponent(id)}`;
  const trial = (await callApi(path, { signal })) as StoredTrial | null;
  // Never show a trial that claims to be more complete, fresher or more real than it is.
  if (typeof trial?.simulated !== "boolean" || !isConsistent(trial)) {
    throw new Error("Unexpected trial");
  }
  return trial;
}

export async function loadTrials(
  before: string | null,
  signal: AbortSignal,
): Promise<TrialPageData> {
  const query = before ? `?before=${encodeURIComponent(before)}` : "";
  const page = (await callApi(`/api/trials${query}`, { signal })) as TrialPageData | null;
  if (!Array.isArray(page?.trials)) throw new Error("Unexpected history");
  return page;
}

/** What the fake model can be asked to do, to see how the app handles it. */
export const behaviors = [
  { id: "completed", name: "Everyone answers" },
  { id: "retried", name: "Two participants need a second attempt" },
  { id: "advocate_failed", name: "An advocate fails twice" },
  { id: "judge_failed", name: "A judge fails twice" },
  { id: "outcome_unknown", name: "An advocate’s connection is lost" },
] as const;
export type Behavior = (typeof behaviors)[number]["id"];

export type Start = {
  /** Chosen once for each start, so that repeating a lost request can't start two trials. */
  request_id: string;
  mode: Mode;
  assignments: Assignments;
  recovery_allowed: boolean;
  behavior?: Behavior;
};

export async function startTrial(start: Start): Promise<string> {
  const answer = (await callApi("/api/trials", { method: "POST", body: start })) as {
    trial_id?: unknown;
  } | null;
  if (typeof answer?.trial_id !== "string") throw new Error("Unexpected start reply");
  return answer.trial_id;
}
