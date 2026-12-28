type Participant = {
  id: string;
  name: string;
  /** What a judge judges by. The names are the ones in the official profiles. */
  framework?: string;
  basis?: string;
};

export const roleGroups: ReadonlyArray<{ name: string; roles: Participant[] }> = [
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
    name: "Judiciary",
    roles: [
      {
        id: "judge_a",
        name: "Judge A",
        framework: "Duty and Right",
        basis: "Profile based on Kant",
      },
      {
        id: "judge_b",
        name: "Judge B",
        framework: "Harm and Liberty",
        basis: "Profile based on Mill",
      },
      {
        id: "judge_c",
        name: "Judge C",
        framework: "Power and Responsibility",
        basis: "Profile based on Arendt",
      },
    ],
  },
];

export const participants: Record<string, Participant> = Object.fromEntries(
  roleGroups.flatMap((group) => group.roles.map((role) => [role.id, role])),
);

export const roleNames: Record<string, string> = Object.fromEntries(
  Object.values(participants).map(({ id, name }) => [id, name]),
);

export const roleIds: string[] = roleGroups.flatMap((group) => group.roles.map((role) => role.id));

/** One problem of a setup in words, with the role it belongs to. */
export function issueText({ path, message }: { path: string; message: string }): string {
  const name = roleNames[path.replace("assignments.", "")];
  return `${name ? `${name}: ` : ""}${message}.`;
}
