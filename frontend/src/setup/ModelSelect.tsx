import { useId } from "react";
import type { ModelList } from "./api";

type ModelSelectProps = {
  label: string;
  models: ModelList["models"];
  value: string;
  problem?: string;
  onChange: (model: string) => void;
};

export function ModelSelect({ label, models, value, problem, onChange }: ModelSelectProps) {
  const id = useId();
  const problemId = `${id}-problem`;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select
        id={id}
        value={value}
        aria-invalid={problem ? true : undefined}
        aria-describedby={problem ? problemId : undefined}
        onChange={(event) => onChange(event.target.value)}
      >
        <option value="">Choose a model</option>
        {models.map((model) => (
          <option key={model.id} value={model.id}>
            {model.label}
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
