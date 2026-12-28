import type { AdvocateRole, CompletedTrial, JudgeRole } from "./trial";

const advocate = (role_id: string, side: AdvocateRole["side"], model: number): AdvocateRole => ({
  role_id,
  kind: "advocate",
  side,
  model: `synthetic/model-${model}`,
  status: "succeeded",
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
  verdict: JudgeRole["output"]["verdict"],
  model: number,
): JudgeRole => ({
  role_id,
  kind: "judge",
  side: null,
  model: `synthetic/model-${model}`,
  status: "succeeded",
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

export const trialFixture: CompletedTrial = {
  mode: "seven_models",
  status: "completed",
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
