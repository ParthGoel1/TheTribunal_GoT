import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "../ui/Button";
import { StatusMessage } from "../ui/StatusMessage";
import { checkConfiguration, type ModelList } from "./api";
import { configurationIssues, type Assignments, type Issue, type Mode } from "./configuration";
import { ModelSelect } from "./ModelSelect";
import { roleGroups, roleIds } from "./roles";

type CheckState =
  | { status: "idle" | "blocked" | "checking" | "valid" | "failed" }
  | { status: "rejected"; issues: Issue[] };

const versions: Array<{ mode: Mode; name: string; hint: string }> = [
  { mode: "single_model", name: "Version 1", hint: "One model plays all seven roles." },
  { mode: "seven_models", name: "Version 2", hint: "Seven different models, one for each role." },
];

export function SetupForm({ list }: { list: ModelList }) {
  const [mode, setMode] = useState<Mode>("single_model");
  const [sharedModel, setSharedModel] = useState(list.models[0]?.id ?? "");
  const [ownModels, setOwnModels] = useState<Assignments>(() =>
    Object.fromEntries(roleIds.map((role, index) => [role, list.models[index]?.id ?? ""])),
  );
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
    apply();
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (issues.length > 0) {
      setCheck({ status: "blocked" });
      form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
      return;
    }
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setCheck({ status: "checking" });
    let result: CheckState;
    try {
      const found = await checkConfiguration(mode, assignments, controller.signal);
      result = found.length === 0 ? { status: "valid" } : { status: "rejected", issues: found };
    } catch {
      result = { status: "failed" };
    }
    if (!controller.signal.aborted) setCheck(result);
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

      <div className="setup-actions">
        <Button type="submit">Check setup</Button>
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
  const role = roleGroups
    .flatMap((group) => [...group.roles])
    .find(({ id }) => path === `assignments.${id}`);
  return role ? `${role.name}: ` : "";
}
