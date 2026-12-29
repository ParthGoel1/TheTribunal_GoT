import { ApiError, callApi, isSignedOut } from "../api";

export type Section = {
  heading: string | null;
  text: string | null;
  items: string[];
  rows: string[][];
};

export type Asset = { label: string; title: string; subtitle: string | null; sections: Section[] };

export type Profile = {
  role_id: string;
  kind: "advocate" | "judge";
  side: "defence" | "prosecution" | null;
  asset: Asset;
};

export type CaseBriefingData = {
  case_id: string;
  snapshot_hash: string;
  question: string;
  charge_sheet: Asset;
  profiles: Profile[];
  /** For readers who are new to the story. It is no evidence, and a trial's own case has none. */
  background?: string[] | null;
};

export type CaseProblem = "missing" | "invalid" | "failed";

export class CaseLoadError extends Error {
  constructor(readonly problem: CaseProblem) {
    super(`Case load problem: ${problem}`);
  }
}

const problemsByCode: Record<string, CaseProblem> = {
  case_assets_missing: "missing",
  case_assets_invalid: "invalid",
};

export const loadCase = (signal: AbortSignal) => load("/api/case", signal);

/** The case as one trial used it. */
export const loadTrialCase = (trialId: string, signal: AbortSignal) =>
  load(`/api/trials/${encodeURIComponent(trialId)}/case`, signal);

async function load(path: string, signal: AbortSignal): Promise<CaseBriefingData> {
  let body: unknown;
  try {
    body = await callApi(path, { signal });
  } catch (error) {
    if (isSignedOut(error)) throw error;
    const code = error instanceof ApiError ? error.code : "";
    throw new CaseLoadError(problemsByCode[code] ?? "failed");
  }
  if (!isCaseBriefing(body)) throw new CaseLoadError("failed");
  return body;
}

/** Guards the parts the page relies on; the server validates the full content. */
function isCaseBriefing(body: unknown): body is CaseBriefingData {
  const data = body as Partial<CaseBriefingData> | null;
  return (
    typeof data?.question === "string" &&
    typeof data.snapshot_hash === "string" &&
    Array.isArray(data.charge_sheet?.sections) &&
    Array.isArray(data.profiles) &&
    data.profiles.length === 7
  );
}
