import { useState, type ReactNode } from "react";
import { Points } from "../results/ResultText";
import type { AdvocateRole, JudgeRole, RoleResult } from "../results/trial";
import { advocatesOf, judgesOf } from "../results/trialParts";
import { outcomeNote } from "../results/wording";
import { participants, roleNames } from "../setup/roles";
import { Reader } from "../ui/Reader";
import type { Pair } from "./comparison";
import { modelName } from "../models";

/** One judge at a time, with everything both trials recorded for that judge. */
export function PairedJudgments({ pair }: { pair: Pair }) {
  const later = judgesOf(pair.later);
  const pairs = judgesOf(pair.earlier).map((judge, index) => [judge, later[index]!] as const);
  const [active, setActive] = useState<string | null>(pairs[0]?.[0].role_id ?? null);
  return (
    <Reader
      label="Reasoning of the judges"
      className="reader-of-three"
      active={active}
      onChange={setActive}
      entries={pairs.map(([one, other]) => ({
        id: one.role_id,
        tab: (
          <>
            <strong>{roleNames[one.role_id]}</strong>
            <span className="tab-detail">{participants[one.role_id]!.framework}</span>
            <span className="tab-verdict">{sameVerdict(one, other)}</span>
          </>
        ),
        content: (
          <PairedText pair={pair} roles={[one, other]}>
            {judgmentParts.map(({ label, show }) => (
              <PairedPart
                key={label}
                label={label}
                earlier={one.output && show(one.output)}
                later={other.output && show(other.output)}
              />
            ))}
          </PairedText>
        ),
      }))}
    />
  );
}

/** One advocate at a time. Both sides keep the frame and the order they have in the case. */
export function PairedArguments({ pair }: { pair: Pair }) {
  const later = advocatesOf(pair.later);
  const pairs = advocatesOf(pair.earlier).map((role, index) => [role, later[index]!] as const);
  const [active, setActive] = useState<string | null>(pairs[0]?.[0].role_id ?? null);
  return (
    <Reader
      label="Arguments of the advocates"
      className="reader-of-four"
      active={active}
      onChange={setActive}
      entries={pairs.map(([one, other]) => ({
        id: one.role_id,
        className: `tab-${one.side}`,
        tab: (
          <>
            <span className="tab-side">{one.side === "defence" ? "Defence" : "Prosecution"}</span>
            <strong>{roleNames[one.role_id]}</strong>
          </>
        ),
        content: (
          <PairedText pair={pair} roles={[one, other]}>
            {argumentParts.map(({ label, show }) => (
              <PairedPart
                key={label}
                label={label}
                earlier={one.output && show(one.output)}
                later={other.output && show(other.output)}
              />
            ))}
          </PairedText>
        ),
      }))}
    />
  );
}

export const sameVerdict = (one: JudgeRole, other: JudgeRole) =>
  one.output?.verdict === other.output?.verdict ? "Same verdict" : "Different verdicts";

type Judgment = NonNullable<JudgeRole["output"]>;
const judgmentParts: Array<{ label: string; show: (output: Judgment) => ReactNode }> = [
  { label: "Verdict", show: ({ verdict }) => <p className="verdict">{verdict}</p> },
  { label: "Main principle", show: ({ main_principle }) => <p className="lead-text">{main_principle}</p> },
  {
    label: "Reasons",
    show: ({ reasons }) => (
      <Points points={reasons.map(({ reason, evidence }) => ({ claim: reason, evidence }))} />
    ),
  },
  { label: "Strongest objection", show: (output) => <p>{output.strongest_objection.statement}</p> },
  { label: "Answer to the objection", show: (output) => <p>{output.strongest_objection.response}</p> },
  { label: "Doubt that could change the verdict", show: ({ doubt }) => <p>{doubt}</p> },
];

type Argument = NonNullable<AdvocateRole["output"]>;
const argumentParts: Array<{ label: string; show: (output: Argument) => ReactNode }> = [
  { label: "Position", show: ({ position }) => <p className="lead-text">{position}</p> },
  {
    label: "Arguments",
    show: (output) => (
      <Points points={output.arguments.map(({ point, evidence }) => ({ claim: point, evidence }))} />
    ),
  },
  {
    label: "Strongest opposing point",
    show: (output) => <p>{output.strongest_counterargument.statement}</p>,
  },
  {
    label: "Answer to that point",
    show: (output) => <p>{output.strongest_counterargument.response}</p>,
  },
  { label: "Doubt that could change the outcome", show: ({ doubt }) => <p>{doubt}</p> },
  { label: "Closing statement", show: ({ closing }) => <p>{closing}</p> },
];

type PairedTextProps = {
  pair: Pair;
  roles: readonly [RoleResult, RoleResult];
  children: ReactNode;
};

/** Matching passages share a row, so that nobody has to search for the other half. */
function PairedText({ pair, roles: [one, other], children }: PairedTextProps) {
  const reusedHere = other.recovered_from?.trial_id === pair.earlier.id;
  return (
    <article className="paired" aria-label={`${roleNames[one.role_id]} in both trials`}>
      <PairedPart
        label="Model"
        earlier={<Model role={one} />}
        later={<Model role={other} />}
        note={
          reusedHere &&
          "The argument was reused from the earlier trial, so both texts are the same."
        }
      />
      {children}
    </article>
  );
}

function Model({ role }: { role: RoleResult }) {
  const note = role.recovered_from ? "Reused from a trial before it" : outcomeNote(role);
  return (
    <>
      <p className="paired-model">{modelName(role.model)}</p>
      {note && <p className="note">{note}</p>}
    </>
  );
}

type PairedPartProps = { label: string; earlier: ReactNode; later: ReactNode; note?: ReactNode };

function PairedPart({ label, earlier, later, note }: PairedPartProps) {
  return (
    <div className="paired-part">
      <h4>{label}</h4>
      {note && <p className="note">{note}</p>}
      <div className="paired-sides">
        <div>
          <p className="paired-trial">Earlier trial</p>
          {earlier}
        </div>
        <div>
          <p className="paired-trial">Later trial</p>
          {later}
        </div>
      </div>
    </div>
  );
}
