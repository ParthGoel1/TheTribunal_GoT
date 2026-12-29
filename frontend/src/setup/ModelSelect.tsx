import { useId } from "react";
import { aboutModel, modelName } from "../models";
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
  const aboutId = `${id}-about`;
  const about = aboutModel(value);
  const describedBy = [about && aboutId, problem && problemId].filter(Boolean).join(" ");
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
        aria-describedby={describedBy || undefined}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">Choose a model</option>
        {models.map((model) => (
          <option key={model.id} value={model.id} disabled={model.problem !== null}>
            {nameOf(model)}
            {model.problem !== null && ` (${problemText(model.problem)})`}
          </option>
        ))}
      </select>
      {about && (
        <p id={aboutId} className="field-about">
          {about}
        </p>
      )}
      {problem && (
        <p id={problemId} className="field-problem">
          {problem}
        </p>
      )}
    </div>
  );
}

/** The list's own label serves for models without a friendly name, such as simulated ones. */
function nameOf({ id, label }: ModelList["models"][number]): string {
  const name = modelName(id);
  return name === id ? label : name;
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
