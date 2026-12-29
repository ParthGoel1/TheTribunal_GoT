import type { ReactNode } from "react";
import { formatDuration, formatUsd } from "../format";
import { participants } from "../setup/roles";
import { StatusIcon } from "../ui/StatusMessage";
import { CallDetails, count } from "./CallDetails";
import type { RoleResult, Trial } from "./trial";
import { attemptProblem, roleState, sourceDoubt } from "./wording";

export const participantColumns = [
  "Participant",
  "Status",
  "Model",
  "Provider",
  "Attempts",
  "Time",
  "Tokens",
  "Cost",
];

/** How the trial ran. Open by itself only if it failed, because then it explains why. */
export function ExecutionDetails({ trial, children }: { trial: Trial; children?: ReactNode }) {
  return (
    <section id="execution" className="trial-part" aria-labelledby="execution-title">
      <h3 id="execution-title">Execution details</h3>
      <details className="execution" open={trial.status === "failed"}>
        <summary>Models, attempts, time and cost of each participant</summary>
        {children}
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Participants in detail">
          <table>
            <thead>
              <tr>
                {participantColumns.map((name) => (
                  <th key={name} scope="col">
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {trial.roles.map((role) => (
                <ParticipantRow key={role.role_id} role={role} trial={trial} />
              ))}
            </tbody>
          </table>
        </div>
        <Notes trial={trial} />
        {trial.roles.map((role) => (
          <CallDetails
            key={role.role_id}
            name={participants[role.role_id]!.name}
            attempts={role.attempts}
          />
        ))}
      </details>
    </section>
  );
}

type ParticipantRowProps = {
  role: RoleResult;
  trial: Trial;
  /** Which trial this is, where a table holds more than one. */
  of?: string;
};

export function ParticipantRow({ role, trial, of }: ParticipantRowProps) {
  const { kind, text } = roleState(role, trial);
  const providers = [
    ...new Set(role.attempts.map(({ provider_name }) => provider_name).filter((name) => name)),
  ];
  return (
    <tr>
      {of && <td>{of}</td>}
      <th scope="row">{participants[role.role_id]!.name}</th>
      <td>
        <span className="cell-status">
          <StatusIcon kind={kind} />
          {text}
        </span>
      </td>
      <td>{role.model}</td>
      <td>{providers.join(", ") || "–"}</td>
      <td>{role.attempts.length}</td>
      <td>{role.duration_ms == null ? "–" : formatDuration(role.duration_ms)}</td>
      <td>{tokens(role)}</td>
      <td>{cost(role)}</td>
    </tr>
  );
}

function tokens({ attempts }: RoleResult): string {
  const known = attempts.filter(
    ({ input_tokens, output_tokens }) => input_tokens != null && output_tokens != null,
  );
  if (known.length === 0) return "–";
  const sum = (field: "input_tokens" | "output_tokens") =>
    count(known.reduce((total, attempt) => total + attempt[field]!, 0));
  return `${sum("input_tokens")} read, ${sum("output_tokens")} written`;
}

/** Adds up what is known. An unknown cost is said to be unknown, never counted as zero. */
function cost({ attempts }: RoleResult): string {
  const costs = attempts.flatMap((attempt) => attempt.cost ?? []);
  if (costs.length === 0) return "–";
  const known = costs.filter(({ usd }) => usd !== null);
  if (known.length === 0) return "Unknown";
  const total = formatUsd(String(known.reduce((sum, { usd }) => sum + Number(usd), 0)));
  return known.length === costs.length ? total : `At least ${total}`;
}

function Notes({ trial }: { trial: Trial }) {
  const notes = trial.roles.flatMap((role) => {
    const { name } = participants[role.role_id]!;
    const source = role.recovered_from;
    return [
      ...role.attempts.map(attemptProblem),
      sourceDoubt(role),
      source && `The argument was reused from trial ${source.trial_id}.`,
    ].flatMap((note) => (note ? [{ name, note }] : []));
  });
  if (notes.length === 0) return null;
  return (
    <div className="execution-notes">
      <h4>What happened on the way</h4>
      <ul>
        {notes.map(({ name, note }) => (
          <li key={`${name} ${note}`}>
            <strong>{name}:</strong> {note}
          </li>
        ))}
      </ul>
    </div>
  );
}
