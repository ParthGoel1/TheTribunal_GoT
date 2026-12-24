import type { Assignments, Issue, Mode } from "./configuration";

export type ModelList = {
  version: string;
  synthetic: boolean;
  models: Array<{ id: string; label: string }>;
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
