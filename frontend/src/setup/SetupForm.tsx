import { useEffect, useRef, useState, type FormEvent } from "react";
import { runSample, scenarios, type Scenario, type Trial } from "../results/trial";
import { Button } from "../ui/Button";
import { StatusMessage } from "../ui/StatusMessage";
import { checkConfiguration, type ModelList } from "./api";
import { configurationIssues, type Assignments, type Issue, type Mode } from "./configuration";
import { ModelSelect } from "./ModelSelect";
import { roleGroups, roleIds, roleNames } from "./roles";

type CheckState =
  | { status: "idle" | "blocked" | "checking" | "valid" | "failed" | "sampling" | "sample-failed" }
  | { status: "rejected"; issues: Issue[] };

const versions: Array<{ mode: Mode; name: string; hint: string }> = [
  { mode: "single_model", name: "Version 1", hint: "One model plays all seven roles." },
  { mode: "seven_models", name: "Version 2", hint: "Seven different models, one for each role." },
];

type SetupFormProps = {
  list: ModelList;
  /** Receives sample results, or null when they no longer match the setup. */
  onSample: (trial: Trial | null) => void;
};

export function SetupForm({ list, onSample }: SetupFormProps) {
  const [mode, setMode] = useState<Mode>("single_model");
  const [sharedModel, setSharedModel] = useState(list.models[0]?.id ?? "");
  const [ownModels, setOwnModels] = useState<Assignments>(() =>
    Object.fromEntries(roleIds.map((role, index) => [role, list.models[index]?.id ?? ""])),
  );
  const [scenario, setScenario] = useState<Scenario>("completed");
  const [check, setCheck] = useState<CheckState>({ status: "idle" });
  const form = useRef<HTMLFormElement>(null);
  const request = useRef<AbortController>(null);
  useEffect(() => () => request.current?.abort(), []);

  const assignments =
    mode === "single_model"
      ? Object.fromEntries(roleIds.map((role) => [role, sharedModel]))
      : ownModels;
  const approved = list.models.map((model) => model.id);
  const issues = configurationIssues(mode, assignments, approved);
  const problemFor = (role: string) =>
    issues.find((issue) => issue.path === `assignments.${role}`)?.message;

  /** Applies a change and discards any answer about the previous setup. */
  const change = (apply: () => void) => {
    request.current?.abort();
    setCheck({ status: "idle" });
    onSample(null);
    apply();
  };

  /** Runs a request for the current setup, unless the setup has a problem to fix first. */
  const send = async (
    pending: CheckState,
    load: (signal: AbortSignal) => Promise<CheckState>,
    failed: CheckState,
  ) => {
    if (issues.length > 0) {
      setCheck({ status: "blocked" });
      form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
      return;
    }
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setCheck(pending);
    let result: CheckState;
    try {
      result = await load(controller.signal);
    } catch {
      result = failed;
    }
    if (!controller.signal.aborted) setCheck(result);
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void send(
      { status: "checking" },
      async (signal) => {
        const found = await checkConfiguration(mode, assignments, signal);
        return found.length === 0 ? { status: "valid" } : { status: "rejected", issues: found };
      },
      { status: "failed" },
    );
  };

  const showSample = () => {
    onSample(null);
    void send(
      { status: "sampling" },
      async (signal) => {
        const trial = await runSample(mode, assignments, scenario, signal);
        if (!signal.aborted) onSample(trial);
        return { status: "idle" };
      },
      { status: "sample-failed" },
    );
  };

  return (
    <form ref={form} onSubmit={submit} noValidate>
      {list.synthetic && (
        <p className="setup-note">
          These are placeholder models for development. They aren’t real and can’t produce arguments
          or judgments.
        </p>
      )}

      <fieldset>
        <legend>Version</legend>
        <div className="versions">
          {versions.map((version) => (
            <label key={version.mode} className="version">
              <input
                type="radio"
                name="mode"
                checked={mode === version.mode}
                onChange={() => change(() => setMode(version.mode))}
              />
              <span>
                <strong>{version.name}</strong> {version.hint}
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      {mode === "single_model" ? (
        <ModelSelect
          label="Model for all seven roles"
          models={list.models}
          value={sharedModel}
          problem={issues[0]?.message}
          onChange={(model) => change(() => setSharedModel(model))}
        />
      ) : (
        <div className="role-groups">
          {roleGroups.map((group) => (
            <fieldset key={group.name}>
              <legend>{group.name}</legend>
              {group.roles.map((role) => (
                <ModelSelect
                  key={role.id}
                  label={role.name}
                  models={list.models}
                  value={ownModels[role.id] ?? ""}
                  problem={problemFor(role.id)}
                  onChange={(model) =>
                    change(() => setOwnModels((current) => ({ ...current, [role.id]: model })))
                  }
                />
              ))}
            </fieldset>
          ))}
        </div>
      )}

      {list.synthetic && (
        <div className="field">
          <label htmlFor="sample-scenario">Sample to show</label>
          <select
            id="sample-scenario"
            value={scenario}
            onChange={(event) => change(() => setScenario(event.target.value as Scenario))}
          >
            {scenarios.map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </div>
      )}

      <div className="setup-actions">
        <Button type="submit">Check setup</Button>
        {list.synthetic && (
          <Button kind="secondary" onClick={showSample}>
            Show sample results
          </Button>
        )}
        <Button disabled aria-describedby="start-note">
          Start trial
        </Button>
        <p id="start-note">Starting a trial isn’t available yet.</p>
      </div>
      <CheckResult check={check} issues={issues} />
    </form>
  );
}

function CheckResult({ check, issues }: { check: CheckState; issues: Issue[] }) {
  switch (check.status) {
    case "idle":
      return null;
    case "checking":
      return <StatusMessage kind="loading">Checking the setup…</StatusMessage>;
    case "valid":
      return <StatusMessage kind="success">This setup is valid.</StatusMessage>;
    case "failed":
      return (
        <StatusMessage kind="error">
          The setup couldn’t be checked. Check your connection, then try again.
        </StatusMessage>
      );
    case "sampling":
      return <StatusMessage kind="loading">Preparing sample results…</StatusMessage>;
    case "sample-failed":
      return (
        <StatusMessage kind="error">
          The sample results couldn’t be loaded. Check your connection, then try again.
        </StatusMessage>
      );
    case "blocked":
      return (
        <StatusMessage kind="error">
          {issues.length === 1 ? "1 role needs" : `${issues.length} roles need`} a different choice
          before this setup can be checked.
        </StatusMessage>
      );
    case "rejected":
      return (
        <StatusMessage kind="error">
          The server didn’t accept this setup.{" "}
          {check.issues.map((issue) => `${roleName(issue.path)}${issue.message}.`).join(" ")}
        </StatusMessage>
      );
  }
}

function roleName(path: string): string {
  const name = roleNames[path.replace("assignments.", "")];
  return name ? `${name}: ` : "";
}
