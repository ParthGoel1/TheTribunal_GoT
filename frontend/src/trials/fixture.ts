import { trialFixture } from "../results/fixture";
import type { StoredTrial, TrialEntry } from "./trials";

export const trialId = "11111111-1111-4111-8111-111111111111";

const facts = {
  id: trialId,
  case_title: "The Case of the Borrowed Kettle",
  mode: "seven_models",
  simulated: true,
  status: "completed",
  error_category: null,
  created_at: "2026-12-28T10:30:00Z",
  finished_at: "2026-12-28T10:30:12Z",
  duration_ms: 12_345,
  cost: null,
} as const;

const schedule = {
  parallel_calls: 4,
  parallel_calls_by_model: {},
  busy_wait_seconds: 30,
  other_wait_seconds: 2,
  longest_requested_wait_seconds: 60,
  sending_limit_seconds: 540,
};

export const storedTrial: StoredTrial = {
  ...trialFixture,
  ...facts,
  allowlist_version: "synthetic-1",
  snapshot_hash: "abcdef0123456789".repeat(4),
  versions: { case: "c1", prompts: "p1", output_format: "o1", settings: "s1" },
  schedule,
  recovery_allowed: false,
  question: "Was borrowing the kettle justified?",
  human_judgment: null,
  roles: trialFixture.roles.map((role) => ({ ...role, duration_ms: 2100 })),
};

export const entry: TrialEntry = {
  ...facts,
  reused_arguments: 0,
  models: [1, 2, 3, 4, 5, 6, 7].map((n) => `synthetic/model-${n}`),
  judged: false,
  clean_experiment: true,
};

export const laterId = "22222222-2222-4222-8222-222222222222";
const model = "synthetic/model-1";
/** A Version 1 trial of the next day, in which Judge B decided differently. */
export const laterTrial: StoredTrial = {
  ...storedTrial,
  id: laterId,
  mode: "single_model",
  created_at: "2026-12-29T10:30:00Z",
  finished_at: "2026-12-29T10:30:20Z",
  duration_ms: 20_000,
  roles: storedTrial.roles.map((role) => {
    if (role.role_id !== "judge_b" || role.kind !== "judge") return { ...role, model };
    return {
      ...role,
      model,
      output: { ...role.output!, verdict: "JUSTIFIED", main_principle: "Another principle" },
    };
  }),
};
