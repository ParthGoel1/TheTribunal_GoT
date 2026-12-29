import { callApi, loadFile } from "../api";
import { isConsistent, type Trial } from "../results/trial";
import { isRunning } from "../results/wording";
import type { Estimate } from "../setup/api";
import { versions, type Assignments, type Mode } from "../setup/configuration";

export const humanVerdicts = ["JUSTIFIED", "NOT JUSTIFIED", "UNDECIDED"] as const;
export type HumanVerdict = (typeof humanVerdicts)[number];
/** What the reviewer decided about a trial. It never becomes part of what the AI wrote. */
export type HumanJudgment = {
  verdict: HumanVerdict;
  reasoning: string | null;
  created_at: string;
  updated_at: string;
};
/** The server counts characters like this too, so an emoji is one and not two. */
export const MAX_REASONING = 5000;
export const lengthOf = (text: string) => [...text].length;

type Facts = {
  id: string;
  /** From the version of the case that the trial used. */
  case_title: string;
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

export type Schedule = {
  parallel_calls: number | null;
  /** Lower limits of single models. */
  parallel_calls_by_model: Record<string, number>;
  busy_wait_seconds: number | null;
  other_wait_seconds: number | null;
  longest_requested_wait_seconds: number | null;
  sending_limit_seconds: number | null;
};

export type TrialEntry = Facts & {
  reused_arguments: number;
  /** Every model that was chosen, each one once. */
  models: string[];
  /** Whether the reviewer has saved a judgment. */
  judged: boolean;
  /** Complete, fresh and from confirmed sources, or simulated throughout. */
  clean_experiment: boolean;
};
export type StoredTrial = Trial &
  Facts & {
    allowlist_version: string;
    snapshot_hash: string;
    /** A hash of each part of the snapshot. Null if the trial didn't record that part. */
    versions: {
      case: string;
      prompts: string | null;
      output_format: string | null;
      settings: string | null;
    };
    /** When calls were sent. It isn't part of the settings above. Null if not recorded. */
    schedule: Schedule;
    recovery_allowed: boolean;
    question: string;
    human_judgment: HumanJudgment | null;
  };
export type TrialPageData = { trials: TrialEntry[]; next: string | null };

export const versionName = (mode: Mode) => `${versions[mode].number}: ${versions[mode].name}`;
export const isActive = isRunning;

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

/** Saves the reviewer's one judgment of this trial, or replaces it. */
export async function saveJudgment(
  trialId: string,
  judgment: { verdict: HumanVerdict; reasoning: string | null },
): Promise<HumanJudgment> {
  const path = `/api/trials/${encodeURIComponent(trialId)}/human-judgment`;
  const saved = (await callApi(path, { method: "PUT", body: judgment })) as HumanJudgment | null;
  if (saved?.verdict !== judgment.verdict) throw new Error("Unexpected judgment reply");
  return saved;
}

export type ExportKind = "protocol" | "ledger";

/** Saves one file of an ended trial exactly as the server sent it, and returns its name. */
export async function saveExport(
  trialId: string,
  kind: ExportKind,
  signal: AbortSignal,
): Promise<string> {
  const { name, content } = await loadFile(
    `/api/trials/${encodeURIComponent(trialId)}/${kind}`,
    signal,
  );
  const link = document.createElement("a");
  link.href = URL.createObjectURL(content);
  link.download = name;
  link.click();
  // Not at once: some browsers start reading the file only after this code has finished.
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
  return name;
}

/** Something that differs from the original trial, so it can't be repeated. */
export type Obstacle = { code: string; message: string; role_ids: string[] };
export type RerunPlan = {
  mode: Mode;
  assignments: Assignments;
  simulated: boolean;
  obstacles: Obstacle[];
  /** Whether calls would be sent at other times than in the original. */
  schedule_changed: boolean;
  /** At current prices. Null if a rerun is impossible. */
  estimate: Estimate | null;
};

const rerunPath = (trialId: string) => `/api/trials/${encodeURIComponent(trialId)}/rerun`;

/** Asks what a rerun would do. Nothing is started, stored or sent to a model. */
export async function loadRerunPlan(trialId: string, signal: AbortSignal): Promise<RerunPlan> {
  const plan = (await callApi(rerunPath(trialId), { signal })) as RerunPlan | null;
  if (!Array.isArray(plan?.obstacles) || (plan.obstacles.length === 0 && !plan.estimate)) {
    throw new Error("Unexpected rerun plan");
  }
  return plan;
}

/** Starts a new trial with the setup of an earlier one, after the reviewer has confirmed it. */
export async function startRerun(trialId: string, requestId: string): Promise<string> {
  const body = { request_id: requestId, confirmed: true };
  return startedTrial(await callApi(rerunPath(trialId), { method: "POST", body }));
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
  return startedTrial(await callApi("/api/trials", { method: "POST", body: start }));
}

function startedTrial(reply: unknown): string {
  const answer = reply as { trial_id?: unknown } | null;
  if (typeof answer?.trial_id !== "string") throw new Error("Unexpected start reply");
  return answer.trial_id;
}
