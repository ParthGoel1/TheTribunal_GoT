export const roleGroups = [
  {
    name: "Defence",
    roles: [
      { id: "jon_snow", name: "Jon Snow" },
      { id: "tyrion_lannister", name: "Tyrion Lannister" },
    ],
  },
  {
    name: "Prosecution",
    roles: [
      { id: "daenerys_targaryen", name: "Daenerys Targaryen" },
      { id: "grey_worm", name: "Grey Worm" },
    ],
  },
  {
    name: "Judges",
    roles: [
      { id: "judge_a", name: "Judge A" },
      { id: "judge_b", name: "Judge B" },
      { id: "judge_c", name: "Judge C" },
    ],
  },
] as const;

export const roleNames: Record<string, string> = Object.fromEntries(
  roleGroups.flatMap((group) => group.roles.map((role) => [role.id, role.name])),
);

export const roleIds: string[] = roleGroups.flatMap((group) => group.roles.map((role) => role.id));

/** One problem of a setup in words, with the role it belongs to. */
export function issueText({ path, message }: { path: string; message: string }): string {
  const name = roleNames[path.replace("assignments.", "")];
  return `${name ? `${name}: ` : ""}${message}.`;
}
