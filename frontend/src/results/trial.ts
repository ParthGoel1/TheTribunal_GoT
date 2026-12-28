import type { Assignments, Mode } from "../setup/configuration";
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

type RoleBase = { role_id: string; model: string; status: "succeeded" };
export type AdvocateRole = RoleBase & {
  kind: "advocate";
  side: "defence" | "prosecution";
  output: Argument;
};
export type JudgeRole = RoleBase & { kind: "judge"; side: null; output: Judgment };

export type CompletedTrial = {
  mode: Mode;
  status: "completed";
  roles: Array<AdvocateRole | JudgeRole>;
};

/** Runs the pipeline with a fake model. The server never returns real model output here. */
export async function runSample(
  mode: Mode,
  assignments: Assignments,
  signal: AbortSignal,
): Promise<CompletedTrial> {
  const response = await fetch("/api/sample-trials", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, assignments }),
    signal,
  });
  if (!response.ok) throw new Error(`Sample trial returned ${response.status}`);
  const body = (await response.json()) as { sample?: unknown; trial?: CompletedTrial } | null;
  // Never show an unlabeled, failed or partial trial as a set of sample results.
  if (
    body?.sample !== true ||
    body.trial?.status !== "completed" ||
    !roleIds.every((id, index) => body.trial?.roles[index]?.role_id === id) ||
    !body.trial.roles.every((role) => role.output)
  ) {
    throw new Error("Unexpected sample trial");
  }
  return body.trial;
}
