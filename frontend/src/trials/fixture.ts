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

export const storedTrial: StoredTrial = {
  ...trialFixture,
  ...facts,
  allowlist_version: "synthetic-1",
  snapshot_hash: "abcdef0123456789".repeat(4),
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
};
