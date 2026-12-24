import { roleIds } from "./roles";

export type Mode = "single_model" | "seven_models";
export type Assignments = Record<string, string>;
export type Issue = { path: string; code: string; message: string };

/**
 * Returns every problem with a configuration; an empty list means it is valid.
 * This gives quick feedback only: the server applies the same rules and decides.
 * Keep in step with backend/app/model_config.py.
 */
export function configurationIssues(
  mode: Mode,
  assignments: Assignments,
  approved: string[],
): Issue[] {
  const issues: Issue[] = [];
  const known = roleIds.filter((role) => Object.hasOwn(assignments, role));
  const chosen = known.map((role) => assignments[role]);

  if (known.length !== Object.keys(assignments).length) {
    issues.push({
      path: "assignments",
      code: "unknown_role",
      message: "Only the seven known roles are used",
    });
  }
  if (mode === "single_model" && new Set(chosen).size > 1) {
    issues.push({
      path: "assignments",
      code: "mixed_models",
      message: "All seven roles must use one model",
    });
  }
  for (const role of roleIds) {
    const path = `assignments.${role}`;
    const model = assignments[role];
    if (model === undefined) {
      issues.push({ path, code: "missing_role", message: "This role needs a model" });
    } else if (!approved.includes(model)) {
      issues.push({
        path,
        code: "unapproved_model",
        message: "Choose a model from the approved list",
      });
    } else if (mode === "seven_models" && chosen.filter((other) => other === model).length > 1) {
      issues.push({ path, code: "duplicate_model", message: "Each role needs a different model" });
    }
  }
  return issues;
}
