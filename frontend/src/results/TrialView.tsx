import { useId, type ReactNode } from "react";
import { formatDate, formatDuration } from "../format";
import { roleNames } from "../setup/roles";
import "../ui/layout.css";
import { StatusIcon, StatusMessage } from "../ui/StatusMessage";
import "./results.css";
import type { AdvocateRole, JudgeRole, RecoverySource, RoleResult, Trial } from "./trial";
import { CallDetails } from "./CallDetails";
import { attemptProblem, missingResult, roleState, sourceDoubt, trialState } from "./wording";

/** What every card needs to know. The tag marks each card, for example as a sample. */
type CardContext = { trial: Trial; tag?: string };

/** One trial in any state: running, complete, recovered or failed. Place it below an h2. */
export function TrialView({ trial, tag }: CardContext) {
  const judges = trial.roles.filter((role) => role.kind === "judge");
  const advocates = trial.roles.filter((role) => role.kind === "advocate");
  const { kind, text } = trialState(trial);
  const context = { trial, tag };
  return (
    <>
      <StatusMessage kind={kind}>{text}</StatusMessage>
      {trial.identity === "unverified" && (
        <StatusMessage kind="unknown">
          This isn’t a verified experiment: it isn’t certain who gave every result. Comparisons
          leave it out. The cards below say which results are affected.
        </StatusMessage>
      )}
      <Progress trial={trial} />

      <h3>Judgments</h3>
      <p>Each judgment stands alone. Tribunal doesn’t combine them.</p>
      <div className="judges">
        {judges.map((judge) => (
          <JudgmentCard key={judge.role_id} judge={judge} {...context} />
        ))}
      </div>

      <h3>Advocates</h3>
      <div className="sides">
        <Side name="Defence arguments" side="defence" advocates={advocates} {...context} />
        <Side name="Prosecution arguments" side="prosecution" advocates={advocates} {...context} />
      </div>
    </>
  );
}

function Progress({ trial }: { trial: Trial }) {
  const headingId = useId();
  return (
    <section className="progress" aria-labelledby={headingId}>
      <h3 id={headingId}>Progress by role</h3>
      <ol>
        {trial.roles.map((role) => {
          const { kind, text } = roleState(role, trial);
          return (
            <li key={role.role_id}>
              <StatusIcon kind={kind} />
              <span>
                <strong>{roleNames[role.role_id]}</strong> {text}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

type SideProps = CardContext & {
  name: string;
  side: AdvocateRole["side"];
  advocates: AdvocateRole[];
};

function Side({ name, side, advocates, ...context }: SideProps) {
  const headingId = `results-${side}`;
  return (
    <section className={`side side-${side}`} aria-labelledby={headingId}>
      <h4 id={headingId}>{name}</h4>
      {advocates
        .filter((advocate) => advocate.side === side)
        .map((advocate) => (
          <ArgumentCard key={advocate.role_id} advocate={advocate} {...context} />
        ))}
    </section>
  );
}

function JudgmentCard({ judge, ...context }: CardContext & { judge: JudgeRole }) {
  const { output } = judge;
  if (!output) return <ResultCard role={judge} level={4} {...context} />;
  return (
    <ResultCard role={judge} level={4} {...context}>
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

function ArgumentCard({ advocate, ...context }: CardContext & { advocate: AdvocateRole }) {
  const { output } = advocate;
  if (!output) return <ResultCard role={advocate} level={5} {...context} />;
  return (
    <ResultCard role={advocate} level={5} {...context}>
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

type ResultCardProps = CardContext & { role: RoleResult; level: 4 | 5; children?: ReactNode };

/** One frame for every participant, so none is given more weight. */
function ResultCard({ role, level, trial, tag, children }: ResultCardProps) {
  const headingId = useId();
  const Heading = `h${level}` as const;
  const answeredBy = role.attempts.at(-1)?.returned_model;
  const source = sourceDoubt(role);
  const problems = role.attempts.map(attemptProblem).filter((problem) => problem !== null);
  return (
    <article className="panel result" aria-labelledby={headingId}>
      <div className="result-title">
        <Heading id={headingId}>{roleNames[role.role_id]}</Heading>
        {tag && <span className="tag">{tag}</span>}
      </div>
      <p className="model">Model: {role.model}</p>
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
      {children ?? <p className="missing">{missingResult(role, trial)}</p>}
      <CallDetails attempts={role.attempts} />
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

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}
