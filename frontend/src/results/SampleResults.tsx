import { useEffect, useId, useRef, type ReactNode } from "react";
import { roleNames } from "../setup/roles";
import "../ui/layout.css";
import "./results.css";
import type { AdvocateRole, CompletedTrial, JudgeRole } from "./trial";

export function SampleResults({ trial }: { trial: CompletedTrial }) {
  const region = useRef<HTMLElement>(null);
  useEffect(() => region.current?.focus(), []);

  const judges = trial.roles.filter((role) => role.kind === "judge");
  const advocates = trial.roles.filter((role) => role.kind === "advocate");
  return (
    <section className="results" aria-labelledby="results-title" tabIndex={-1} ref={region}>
      <h2 id="results-title">Sample results</h2>
      <p className="sample-notice">
        This is placeholder text from a fake model. No AI was used, and the verdicts mean nothing
        about the case.
      </p>

      <h3>Judgments</h3>
      <p>Each judgment stands alone. Tribunal doesn’t combine them.</p>
      <div className="judges">
        {judges.map((judge) => (
          <JudgmentCard key={judge.role_id} judge={judge} />
        ))}
      </div>

      <h3>Advocates</h3>
      <div className="sides">
        <Side name="Defence arguments" side="defence" advocates={advocates} />
        <Side name="Prosecution arguments" side="prosecution" advocates={advocates} />
      </div>
    </section>
  );
}

type SideProps = { name: string; side: AdvocateRole["side"]; advocates: AdvocateRole[] };

function Side({ name, side, advocates }: SideProps) {
  const headingId = `results-${side}`;
  return (
    <section className={`side side-${side}`} aria-labelledby={headingId}>
      <h4 id={headingId}>{name}</h4>
      {advocates
        .filter((advocate) => advocate.side === side)
        .map((advocate) => (
          <ArgumentCard key={advocate.role_id} advocate={advocate} />
        ))}
    </section>
  );
}

function JudgmentCard({ judge }: { judge: JudgeRole }) {
  const { output } = judge;
  return (
    <ResultCard role={judge} level={4}>
      <p className="verdict">{output.verdict}</p>
      <dl>
        <Detail label="Main principle">{output.main_principle}</Detail>
        <Detail label="Reasons">
          <ol>
            {output.reasons.map((reason, index) => (
              <li key={index}>
                <p>{reason.reason}</p>
                <p className="evidence">{reason.evidence}</p>
              </li>
            ))}
          </ol>
        </Detail>
        <Detail label="Strongest objection">{output.strongest_objection.statement}</Detail>
        <Detail label="Answer to the objection">{output.strongest_objection.response}</Detail>
        <Detail label="Doubt that could change the verdict">{output.doubt}</Detail>
      </dl>
    </ResultCard>
  );
}

function ArgumentCard({ advocate }: { advocate: AdvocateRole }) {
  const { output } = advocate;
  return (
    <ResultCard role={advocate} level={5}>
      <dl>
        <Detail label="Position">{output.position}</Detail>
        <Detail label="Arguments">
          <ol>
            {output.arguments.map((argument, index) => (
              <li key={index}>
                <p>{argument.point}</p>
                <p className="evidence">{argument.evidence}</p>
              </li>
            ))}
          </ol>
        </Detail>
        <Detail label="Strongest point against">
          {output.strongest_counterargument.statement}
        </Detail>
        <Detail label="Answer to that point">{output.strongest_counterargument.response}</Detail>
        <Detail label="Doubt that could change the outcome">{output.doubt}</Detail>
        <Detail label="Closing">{output.closing}</Detail>
      </dl>
    </ResultCard>
  );
}

type ResultCardProps = { role: AdvocateRole | JudgeRole; level: 4 | 5; children: ReactNode };

/** One frame for every participant, so none is given more weight. */
function ResultCard({ role, level, children }: ResultCardProps) {
  const headingId = useId();
  const Heading = `h${level}` as const;
  return (
    <article className="panel result" aria-labelledby={headingId}>
      <div className="result-title">
        <Heading id={headingId}>{roleNames[role.role_id]}</Heading>
        <span className="sample-tag">Sample</span>
      </div>
      <p className="model">Model: {role.model}</p>
      {children}
    </article>
  );
}

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
