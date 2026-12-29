import type { AdvocateRole, Attempt, JudgeRole, Judgment, RoleResult, Trial } from "./trial";
import type { Issue } from "../setup/configuration";

const fresh = { attempts: [{ number: 1, status: "succeeded", error: null }], recovered_from: null } satisfies Partial<RoleResult>;

const advocate = (role_id: string, side: AdvocateRole["side"], model: number): AdvocateRole => ({
  role_id,
  kind: "advocate",
  side,
  model: `synthetic/model-${model}`,
  status: "succeeded",
  ...fresh,
  output: {
    position: `Position of ${role_id}`,
    arguments: [1, 2, 3].map((n) => ({
      point: `Point ${n} of ${role_id}`,
      evidence: `Evidence ${n} of ${role_id}`,
    })),
    strongest_counterargument: {
      statement: `Counterpoint for ${role_id}`,
      response: `Answer from ${role_id}`,
    },
    doubt: `Doubt of ${role_id}`,
    closing: `Closing of ${role_id}`,
  },
});

const judge = (
  role_id: string,
  verdict: Judgment["verdict"],
  model: number,
): JudgeRole => ({
  role_id,
  kind: "judge",
  side: null,
  model: `synthetic/model-${model}`,
  status: "succeeded",
  ...fresh,
  output: {
    verdict,
    main_principle: `Principle of ${role_id}`,
    reasons: [1, 2].map((n) => ({
      reason: `Reason ${n} of ${role_id}`,
      evidence: `Facts ${n} of ${role_id}`,
    })),
    strongest_objection: {
      statement: `Objection to ${role_id}`,
      response: `Reply from ${role_id}`,
    },
    doubt: `Assumption of ${role_id}`,
  },
});

export const trialFixture: Trial = {
  mode: "seven_models",
  status: "completed",
  error_category: null,
  roles: [
    advocate("jon_snow", "defence", 1),
    advocate("tyrion_lannister", "defence", 2),
    advocate("daenerys_targaryen", "prosecution", 3),
    advocate("grey_worm", "prosecution", 4),
    judge("judge_a", "JUSTIFIED", 5),
    judge("judge_b", "NOT JUSTIFIED", 6),
    judge("judge_c", "JUSTIFIED", 7),
  ],
};

const failed = (number: number, category: string, issues: Issue[] = []): Attempt => ({
  number,
  status: "failed",
  error: { category, issues },
});
const uncertain = (category: string): Attempt => ({
  number: 1,
  status: "uncertain",
  error: { category, issues: [] },
});
const issues = [
  { path: "arguments", code: "missing", message: "This field is required" },
  { path: "closing", code: "missing", message: "This field is required" },
];

/** Changes some roles of the completed trial. A role without a result has no output. */
function variant(trial: Partial<Trial>, changes: Record<string, Partial<RoleResult>>): Trial {
  const roles = trialFixture.roles.map((role) => {
    const change = changes[role.role_id];
    if (!change) return role;
    const kept = change.status === "succeeded" || change.status === "recovered";
    return { ...role, ...change, output: kept ? role.output : null } as RoleResult;
  });
  return { ...trialFixture, ...trial, roles };
}

const notStarted: Partial<RoleResult> = { status: "pending", attempts: [] };
const noJudges = { judge_a: notStarted, judge_b: notStarted, judge_c: notStarted };

export const retriedTrial = variant(
  {},
  {
    tyrion_lannister: {
      status: "succeeded",
      attempts: [
        failed(1, "invalid_output", issues),
        { number: 2, status: "succeeded", error: null },
      ],
    },
  },
);

export const runningTrial = variant(
  { status: "running_advocates" },
  {
    tyrion_lannister: {
      status: "running",
      attempts: [
        failed(1, "invalid_output", issues),
        { number: 2, status: "pending", error: null },
      ],
    },
    grey_worm: { status: "running", attempts: [{ number: 1, status: "pending", error: null }] },
    ...noJudges,
  },
);

const busy = (number: number): Attempt => ({
  ...failed(number, "rate_limited"),
  rate_limit_reason: "provider",
});

/** Version 1 with a busy model: one waits for its retry, and the others for their turn. */
export const takingTurnsTrial = variant(
  { status: "running_advocates" },
  {
    jon_snow: { status: "failed", attempts: [busy(1)] },
    tyrion_lannister: { status: "running", attempts: [{ number: 1, status: "pending", error: null }] },
    daenerys_targaryen: notStarted,
    grey_worm: notStarted,
    ...noJudges,
  },
);

/** What the owner's testing found on 29 December 2026: three advocates were refused twice. */
export const busyTrial = variant(
  { status: "failed", error_category: "role_failed" },
  {
    jon_snow: { status: "failed", attempts: [busy(1), busy(2)] },
    daenerys_targaryen: { status: "failed", attempts: [busy(1), busy(2)] },
    grey_worm: { status: "failed", attempts: [busy(1), busy(2)] },
    ...noJudges,
  },
);

export const recoveredTrial = variant(
  { status: "completed_recovered" },
  {
    grey_worm: {
      status: "recovered",
      attempts: [failed(1, "model_error"), failed(2, "model_error")],
      recovered_from: {
        trial_id: "7d0c4f7e-0000-4000-8000-000000000001",
        attempt_id: "7d0c4f7e-0000-4000-8000-000000000002",
        attempt_number: 1,
        model: "synthetic/model-4",
        returned_model: "synthetic/model-4-build-7",
        completed_at: "2026-12-20T10:30:00Z",
      },
    },
  },
);

export const advocateFailedTrial = variant(
  { status: "failed", error_category: "role_failed" },
  {
    daenerys_targaryen: {
      status: "failed",
      attempts: [failed(1, "invalid_output", issues), failed(2, "model_error")],
    },
    ...noJudges,
  },
);

export const judgeFailedTrial = variant(
  { status: "failed", error_category: "role_failed" },
  { judge_c: { status: "failed", attempts: [failed(1, "model_error"), failed(2, "model_error")] } },
);

export const unknownOutcomeTrial = variant(
  { status: "failed", error_category: "role_failed" },
  { jon_snow: { status: "uncertain", attempts: [uncertain("timeout")] }, ...noJudges },
);

export const interruptedTrial = variant(
  { status: "failed", error_category: "interrupted" },
  { jon_snow: { status: "uncertain", attempts: [uncertain("interrupted")] }, ...noJudges },
);
