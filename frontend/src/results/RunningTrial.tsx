import { participants } from "../setup/roles";
import { Button } from "../ui/Button";
import { StatusIcon } from "../ui/StatusMessage";
import { Arguments } from "./Arguments";
import type { RoleResult, Trial } from "./trial";
import { advocatesOf, judgesOf } from "./trialParts";
import { roleState, waitsForTurn } from "./wording";
import { modelName } from "../models";

type RunningTrialProps = { trial: Trial; tag?: string; onShowCase?: () => void };

/** The two stages of a trial, with nothing but what the server has reported. */
export function RunningTrial({ trial, tag, onShowCase }: RunningTrialProps) {
  const advocates = advocatesOf(trial);
  const finished = advocates.filter((advocate) => advocate.output);
  return (
    <>
      <section className="stages" aria-labelledby="stages-title">
        <h3 id="stages-title">Progress</h3>
        <ol>
          <Stage
            title="The advocates argue"
            note="Each one works alone. An unusable reply is asked for once more."
            roles={advocates}
            trial={trial}
          />
          <Stage
            title="The judges decide"
            note="They start when all four arguments have been checked and saved. Their judgments appear here together, when all three are ready."
            roles={judgesOf(trial)}
            trial={trial}
          />
        </ol>
        {trial.roles.some((role) => waitsForTurn(role, trial)) && (
          <p className="stages-note">
            Some models take one question at a time, so participants with the same model take turns.
            None of them sees what another one wrote.
          </p>
        )}
        <p className="stages-note">
          The trial runs on the server. You can reload or leave this page and come back; that
          neither stops the trial nor starts another.
        </p>
        {onShowCase && (
          <Button kind="secondary" onClick={onShowCase}>
            View case record
          </Button>
        )}
      </section>
      {finished.length > 0 && (
        <Arguments trial={trial} tag={tag} advocates={finished} onShowCase={undefined} />
      )}
    </>
  );
}

type StageProps = { title: string; note: string; roles: RoleResult[]; trial: Trial };

function Stage({ title, note, roles, trial }: StageProps) {
  return (
    <li className="stage">
      <h4>{title}</h4>
      <p className="note">{note}</p>
      <ul aria-label={title}>
        {roles.map((role) => {
          const { kind, text } = roleState(role, trial);
          const { name, framework } = participants[role.role_id]!;
          return (
            <li key={role.role_id}>
              <StatusIcon kind={kind} />
              <span className="stage-role">
                <strong>{name}</strong> <span>{text}</span>
                <span className="model stage-model">
                  {framework && `${framework}. `}
                  {modelName(role.model)}
                </span>
              </span>
            </li>
          );
        })}
      </ul>
    </li>
  );
}
