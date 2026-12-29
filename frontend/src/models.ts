import wording from "./model-wording.json";

// Written from the makers' own model pages. docs/verification.md lists them.
const known = new Map(Object.entries(wording));

/** A friendly name for summaries, or the exact ID. Execution details always show the ID. */
export const modelName = (id: string) => known.get(id)?.name ?? id;

/** One sentence for someone who doesn't know the model, or null if there is none. */
export const aboutModel = (id: string) => known.get(id)?.about ?? null;
