import { callApi } from "../api";
import type { Assignments, Issue, Mode } from "./configuration";

export type ModelList = {
  version: string;
  synthetic: boolean;
  /**
   * `underlying_model` is the same for every name of one model.
   * `problem` says why a model can't be used. It is null for a usable one.
   */
  models: Array<{
    id: string;
    label: string;
    underlying_model: string | null;
    problem: string | null;
  }>;
  /** The approved model of each role in each version, or null if none have been chosen. */
  default_assignments?: Record<Mode, Assignments> | null;
};

export type Estimate = {
  /** True if the prices are invented, so nothing real can be concluded from the amounts. */
  synthetic: boolean;
  estimated_usd: string;
  /** What is reserved: a cautious calculation, but no guaranteed limit on the real cost. */
  maximum_usd: string;
  refusal: string | null;
};

export async function loadModels(signal: AbortSignal): Promise<ModelList> {
  const response = await fetch("/api/models", { signal });
  if (!response.ok) throw new Error(`Model list returned ${response.status}`);
  const body = (await response.json()) as Partial<ModelList> | null;
  if (typeof body?.synthetic !== "boolean" || !Array.isArray(body.models)) {
    throw new Error("Unexpected model list");
  }
  return body as ModelList;
}

/** Asks what a setup would cost. Nothing is started, stored or sent to a model. */
export async function loadEstimate(setup: string, signal: AbortSignal): Promise<Estimate> {
  const body: unknown = JSON.parse(setup);
  const estimate = (await callApi("/api/trial-estimates", {
    method: "POST",
    body,
    signal,
  })) as Estimate | null;
  const amounts = [estimate?.estimated_usd, estimate?.maximum_usd];
  if (
    typeof estimate?.synthetic !== "boolean" ||
    !amounts.every((amount) => typeof amount === "string" && Number.isFinite(Number(amount)))
  ) {
    throw new Error("Unexpected estimate");
  }
  return estimate;
}

/** Asks the server to check a setup. Resolves to its issues; an empty list means valid. */
export async function checkConfiguration(
  mode: Mode,
  assignments: Assignments,
  signal: AbortSignal,
): Promise<Issue[]> {
  const response = await fetch("/api/configuration-checks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, assignments }),
    signal,
  });
  if (!response.ok) throw new Error(`Configuration check returned ${response.status}`);
  const body = (await response.json()) as { valid?: unknown; issues?: unknown } | null;
  const issues = body?.issues;
  if (!Array.isArray(issues) || body?.valid !== (issues.length === 0)) {
    throw new Error("Unexpected configuration check");
  }
  return issues as Issue[];
}
