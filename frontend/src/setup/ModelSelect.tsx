import { useId } from "react";
import type { ModelList } from "./api";

type ModelSelectProps = {
  label: string;
  /** Says more about the label, such as what a judge judges by. */
  detail?: string;
  models: ModelList["models"];
  value: string;
  problem?: string;
  onChange: (model: string) => void;
};

export function ModelSelect({ label, detail, models, value, problem, onChange }: ModelSelectProps) {
  const id = useId();
  const problemId = `${id}-problem`;
  return (
    <div className="field">
      <label htmlFor={id}>
        {label}
        {detail && <span className="field-detail"> {detail}</span>}
      </label>
      <select
        id={id}
        value={value}
        aria-invalid={problem ? true : undefined}
        aria-describedby={problem ? problemId : undefined}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">Choose a model</option>
        {models.map((model) => (
          <option key={model.id} value={model.id} disabled={model.problem !== null}>
            {model.label}
            {model.problem !== null && ` (${problemText(model.problem)})`}
          </option>
        ))}
      </select>
      {problem && (
        <p id={problemId} className="field-problem">
          {problem}
        </p>
      )}
    </div>
  );
}

function problemText(problem: string): string {
  switch (problem) {
    case "not_approved":
      return "not approved yet";
    case "unavailable":
      return "unavailable";
    case "unidentified":
      return "not identified yet";
    case "unpriced":
      return "price unknown";
    case "no_provider":
      return "no approved provider";
    case "incompatible":
      return "doesn’t support what a trial needs";
    default:
      return "can’t be used";
  }
}
