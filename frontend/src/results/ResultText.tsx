import { useId, type ReactNode } from "react";
import { formatDate, formatDuration } from "../format";
import { participants, roleNames } from "../setup/roles";
import type { AdvocateRole, JudgeRole, RecoverySource, RoleResult, Trial } from "./trial";
import { attemptProblem, missingResult, sourceDoubt } from "./wording";
import { modelName } from "../models";

type ResultTextProps = { trial: Trial; tag?: string };

const sides = { defence: "Defence", prosecution: "Prosecution" };

/** Everything a judge wrote, exactly as it was stored. */
export function JudgmentText({ judge, ...context }: ResultTextProps & { judge: JudgeRole }) {
  const { framework, basis } = participants[judge.role_id]!;
  const { output } = judge;
  const about = (
    <>
      <p>{framework}</p>
      <p>{basis}</p>
      {output && <p className="verdict">{output.verdict}</p>}
    </>
  );
  return (
    <ResultText role={judge} about={about} {...context}>
      {output && (
        <dl>
          <Detail label="Main principle" lead>
            {output.main_principle}
          </Detail>
          <Detail label="Reasons">
            <Points
              points={output.reasons.map(({ reason, evidence }) => ({ claim: reason, evidence }))}
            />
          </Detail>
          <Detail label="Strongest objection" part="objection">
            {output.strongest_objection.statement}
          </Detail>
          <Detail label="Answer to the objection" part="answer">
            {output.strongest_objection.response}
          </Detail>
          <Detail label="Doubt that could change the verdict">{output.doubt}</Detail>
        </dl>
      )}
    </ResultText>
  );
}

/** Everything an advocate wrote, exactly as it was stored. */
export function ArgumentText({ advocate, ...context }: ResultTextProps & { advocate: AdvocateRole }) {
  const { output } = advocate;
  const about = <p>Advocate for the {sides[advocate.side].toLowerCase()}</p>;
  return (
    <ResultText role={advocate} about={about} {...context}>
      {output && (
        <dl>
          <Detail label="Position" lead>
            {output.position}
          </Detail>
          <Detail label="Arguments">
            <Points
              points={output.arguments.map(({ point, evidence }) => ({ claim: point, evidence }))}
            />
          </Detail>
          <Detail label="Strongest opposing point" part="objection">
            {output.strongest_counterargument.statement}
          </Detail>
          <Detail label="Answer to that point" part="answer">
            {output.strongest_counterargument.response}
          </Detail>
          <Detail label="Doubt that could change the outcome">{output.doubt}</Detail>
          <Detail label="Closing statement">{output.closing}</Detail>
        </dl>
      )}
    </ResultText>
  );
}

export function Points({ points }: { points: Array<{ claim: string; evidence: string }> }) {
  return (
    <ol className="points">
      {points.map(({ claim, evidence }, index) => (
        <li key={index}>
          <p className="claim">{claim}</p>
          <div className="evidence">
            <p className="evidence-label">Supporting evidence</p>
            <p>{evidence}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}

type FrameProps = ResultTextProps & { role: RoleResult; about: ReactNode; children: ReactNode };

/** One frame for every participant, so none is given more weight. */
function ResultText({ role, about, trial, tag, children }: FrameProps) {
  const headingId = useId();
  const answeredBy = role.attempts.at(-1)?.returned_model;
  const source = sourceDoubt(role);
  const problems = role.attempts.map(attemptProblem).filter((problem) => problem !== null);
  return (
    <article className="result" aria-labelledby={headingId}>
      <div className="result-layout">
        <div className="result-about">
          <div className="result-title">
            <h4 id={headingId}>{roleNames[role.role_id]}</h4>
            {tag && <span className="tag">{tag}</span>}
          </div>
          {about}
          <p className="model">Model: {modelName(role.model)}</p>
          {answeredBy && answeredBy !== role.model && !role.recovered_from && (
            <p className="model">Answered by: {answeredBy}</p>
          )}
          {role.duration_ms != null && (
            <p className="model">Time: {formatDuration(role.duration_ms)}</p>
          )}
          {source && <p className="model">{source}</p>}
          {role.recovered_from && <Provenance source={role.recovered_from} />}
          {problems.length > 0 && (
            <ul className="attempts">
              {problems.map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          )}
        </div>
        <div className="result-text">
          {children || <p className="missing">{missingResult(role, trial)}</p>}
        </div>
      </div>
    </article>
  );
}

function Provenance({ source }: { source: RecoverySource }) {
  return (
    <div className="provenance">
      <p>
        <strong>Reused argument</strong>
      </p>
      <p>
        Written on <time dateTime={source.completed_at}>{formatDate(source.completed_at)}</time> for
        trial {source.trial_id}, not for this one. Original model:{" "}
        {source.returned_model ?? source.model}.
      </p>
    </div>
  );
}

type DetailProps = {
  label: string;
  lead?: boolean;
  part?: "objection" | "answer";
  children: ReactNode;
};

function Detail({ label, lead, part, children }: DetailProps) {
  return (
    <div className={part ?? (lead ? "lead-detail" : undefined)}>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
