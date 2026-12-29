import type { Assignments, Issue, Mode } from "../setup/configuration";
import { roleIds } from "../setup/roles";

type Rebuttal = { statement: string; response: string };

export type Argument = {
  position: string;
  arguments: Array<{ point: string; evidence: string }>;
  strongest_counterargument: Rebuttal;
  doubt: string;
  closing: string;
};

export type Judgment = {
  verdict: "JUSTIFIED" | "NOT JUSTIFIED";
  main_principle: string;
  reasons: Array<{ reason: string; evidence: string }>;
  strongest_objection: Rebuttal;
  doubt: string;
};

export type Attempt = {
  number: number;
  status: "pending" | "received" | "succeeded" | "failed" | "uncertain";
  error: { category: string; issues: Issue[] } | null;
  returned_model?: string | null;
  /** The rest is only known for stored trials. Null means that the provider didn't say. */
  requested_settings?: {
    max_output_tokens: number;
    temperature: number | null;
    reasoning: { effort?: string; max_tokens?: number } | null;
  } | null;
  /** The kind of limit, if the service refused because of one. */
  rate_limit_reason?:
    | "provider"
    | "account"
    | "new_account"
    | "held_credit"
    | "unspecified"
    | null;
  provider_name?: string | null;
  provider_request_id?: string | null;
  finish_reason?: string | null;
  latency_ms?: number | null;
  input_tokens?: number | null;
  output_tokens?: number | null;
  /** Already part of the output tokens. */
  reasoning_tokens?: number | null;
  /** Null for a simulated call, because nothing was bought. */
  cost?: CallCost | null;
};

export type CallCost = {
  usd: string | null;
  status: "reported" | "corrected" | "not_sent" | "unknown";
  estimated_usd: string | null;
  maximum_usd: string | null;
};

/** Where a reused argument was first produced. */
export type RecoverySource = {
  trial_id: string;
  attempt_id: string;
  attempt_number: number;
  model: string;
  returned_model: string | null;
  completed_at: string;
};

type RoleBase = {
  role_id: string;
  model: string;
  status: "pending" | "running" | "succeeded" | "recovered" | "failed" | "uncertain";
  attempts: Attempt[];
  recovered_from: RecoverySource | null;
  /** Whether the chosen model and provider are known to have given this result. */
  identity?: "simulated" | "verified" | "unverified" | "conflicting" | null;
  /** Only for a role that answered in a stored trial. */
  duration_ms?: number | null;
};
export type AdvocateRole = RoleBase & {
  kind: "advocate";
  side: "defence" | "prosecution";
  output: Argument | null;
};
export type JudgeRole = RoleBase & { kind: "judge"; side: null; output: Judgment | null };
export type RoleResult = AdvocateRole | JudgeRole;

export type Trial = {
  mode: Mode;
  status:
    | "queued"
    | "running_advocates"
    | "running_judges"
    | "completed"
    | "completed_recovered"
    | "failed";
  error_category: string | null;
  /** "verified" only if all seven results are. Null until there are seven. */
  identity?: "simulated" | "verified" | "unverified" | null;
  roles: RoleResult[];
};

export const scenarios = [
  { id: "completed", name: "Completed trial" },
  { id: "retried", name: "Completed after retries" },
  { id: "in_progress", name: "Trial in progress" },
  { id: "recovered", name: "Trial with a reused argument" },
  { id: "advocate_failed", name: "Failed: an advocate gave no argument" },
  { id: "judge_failed", name: "Failed: a judge gave no judgment" },
  { id: "outcome_unknown", name: "Failed: outcome of a call unknown" },
] as const;
export type Scenario = (typeof scenarios)[number]["id"];

/** Runs the pipeline with a fake model. The server never returns real model output here. */
export async function runSample(
  mode: Mode,
  assignments: Assignments,
  scenario: Scenario,
  signal: AbortSignal,
): Promise<Trial> {
  const response = await fetch("/api/sample-trials", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, assignments, scenario }),
    signal,
  });
  if (!response.ok) throw new Error(`Sample trial returned ${response.status}`);
  const body = (await response.json()) as { sample?: unknown; trial?: Trial } | null;
  // Never show an unlabeled trial, or one that claims to be more complete or fresher than it is.
  if (body?.sample !== true || !body.trial || !isConsistent(body.trial)) {
    throw new Error("Unexpected sample trial");
  }
  return body.trial;
}

/** Whether the state of a trial agrees with its results. */
export function isConsistent({ status, roles }: Trial): boolean {
  if (!Array.isArray(roles)) return false;
  const results = roles.filter((role) => role.output).length;
  const reused = roles.filter((role) => role.status === "recovered").length;
  return (
    roles.length === roleIds.length &&
    roleIds.every((id, index) => roles[index]?.role_id === id) &&
    roles.every(
      (role) =>
        Boolean(role.output) === (role.status === "succeeded" || role.status === "recovered") &&
        Boolean(role.recovered_from) === (role.status === "recovered"),
    ) &&
    (status === "completed" || status === "completed_recovered"
      ? results === roles.length && reused > 0 === (status === "completed_recovered")
      : status !== "failed" || results < roles.length)
  );
}
