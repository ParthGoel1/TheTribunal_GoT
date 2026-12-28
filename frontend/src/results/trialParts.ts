import type { AdvocateRole, JudgeRole, Trial } from "./trial";

export const judgesOf = (trial: Trial) =>
  trial.roles.filter((role): role is JudgeRole => role.kind === "judge");
export const advocatesOf = (trial: Trial) =>
  trial.roles.filter((role): role is AdvocateRole => role.kind === "advocate");

/** Ids of the parts of a trial that its page links to. */
export const trialParts = [
  { id: "judgments", name: "Judgments" },
  { id: "arguments", name: "Advocate arguments" },
  { id: "your-judgment", name: "Your judgment" },
  { id: "execution", name: "Execution details" },
] as const;
