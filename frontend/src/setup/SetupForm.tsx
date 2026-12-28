import { useContext, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, isSignedOut } from "../api";
import { runSample, scenarios, type Scenario, type Trial } from "../results/trial";
import { navigate } from "../router";
import { SessionEnd } from "../session/session";
import { behaviors, startTrial, type Behavior } from "../trials/trials";
import { Button } from "../ui/Button";
import { StatusMessage } from "../ui/StatusMessage";
import { checkConfiguration, type ModelList } from "./api";
import { configurationIssues, type Assignments, type Issue, type Mode } from "./configuration";
import { ModelSelect } from "./ModelSelect";
import { roleGroups, roleIds, roleNames } from "./roles";
import type { Access } from "./TrialSetup";

type CheckState =
  | { status: "idle" | "blocked" | "checking" | "valid" | "failed" | "sampling" | "sample-failed" }
  | { status: "starting" }
  | { status: "not-started"; reason: string }
  | { status: "rejected"; issues: Issue[] };

const versions: Array<{ mode: Mode; name: string; hint: string }> = [
  { mode: "single_model", name: "Version 1", hint: "One model plays all seven roles." },
  { mode: "seven_models", name: "Version 2", hint: "Seven different models, one for each role." },
];

type SetupFormProps = {
  list: ModelList;
  access: Access;
  /** Receives sample results, or null when they no longer match the setup. */
  onSample: (trial: Trial | null) => void;
};

export function SetupForm({ list, access, onSample }: SetupFormProps) {
  const [mode, setMode] = useState<Mode>("single_model");
  const [sharedModel, setSharedModel] = useState(list.models[0]?.id ?? "");
  const [ownModels, setOwnModels] = useState<Assignments>(() =>
    Object.fromEntries(roleIds.map((role, index) => [role, list.models[index]?.id ?? ""])),
  );
  const [scenario, setScenario] = useState<Scenario>("completed");
  const [reuse, setReuse] = useState(false);
  const [behavior, setBehavior] = useState<Behavior>("completed");
  const [check, setCheck] = useState<CheckState>({ status: "idle" });
  const form = useRef<HTMLFormElement>(null);
  const request = useRef<AbortController>(null);
  // Names one intended start. It is kept while its outcome is unknown, so a repeat is harmless.
  const startId = useRef<string>(null);
  const endSession = useContext(SessionEnd);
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
    if (check.status === "starting") return; // The page is about to show that trial.
    startId.current = null;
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

  const start = () => {
    if (check.status === "starting") return;
    void send(
      { status: "starting" },
      async (signal) => {
        startId.current ??= crypto.randomUUID();
        try {
          const id = await startTrial({
            request_id: startId.current,
            mode,
            assignments,
            recovery_allowed: reuse,
            behavior,
          });
          if (!signal.aborted) navigate(`/trials/${id}`);
          return { status: "starting" };
        } catch (error) {
          // Without a code from the API itself, the trial may have started all the same.
          if (!(error instanceof ApiError) || !error.code) throw error;
          startId.current = null; // The API refused, so nothing is left to repeat.
          if (signal.aborted) return { status: "idle" };
          if (isSignedOut(error)) {
            endSession();
          } else if (error.code === "active_trial") {
            navigate(`/trials/${String(error.detail.trial_id)}`, { redirected: true });
          } else if (error.code === "configuration_invalid") {
            return { status: "rejected", issues: error.detail.issues as Issue[] };
          } else {
            return { status: "not-started", reason: refusal(error.code) };
          }
          return { status: "idle" };
        }
      },
      {
        status: "not-started",
        reason:
          "It isn’t clear whether the trial started. Check your connection. It’s safe to try again: this can’t start two trials.",
      },
    );
  };

  const canStart = access === "signed_in" && list.synthetic;
  const offersSamples = access !== "signed_in" && list.synthetic;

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

      {canStart && (
        <>
          <div className="choice">
            <input
              id="reuse"
              type="checkbox"
              checked={reuse}
              aria-describedby="reuse-note"
              onChange={() => change(() => setReuse(!reuse))}
            />
            <div>
              <label htmlFor="reuse">Reuse an earlier argument if an advocate fails</label>
              <p id="reuse-note">
                Only your latest complete trial counts, with the same participant, model and case
                version. A reused argument is always labeled, and judgments are never reused.
              </p>
            </div>
          </div>
          <div className="field">
            <label htmlFor="behavior">What the fake model does</label>
            <select
              id="behavior"
              value={behavior}
              onChange={(event) => change(() => setBehavior(event.target.value as Behavior))}
            >
              {behaviors.map(({ id, name }) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </select>
          </div>
        </>
      )}

      {offersSamples && (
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
        <Button type="submit" kind={canStart ? "secondary" : "primary"}>
          Check setup
        </Button>
        {offersSamples && (
          <Button kind="secondary" onClick={showSample}>
            Show sample results
          </Button>
        )}
        <Button disabled={!canStart} aria-describedby="start-note" onClick={start}>
          {canStart ? "Start simulated trial" : "Start trial"}
        </Button>
        <p id="start-note">{startNote(access, canStart)}</p>
      </div>
      <CheckResult check={check} issues={issues} />
    </form>
  );
}

function startNote(access: Access, canStart: boolean): string {
  if (canStart) return "A fake model writes placeholder text. It’s saved, and it costs nothing.";
  if (access === "signed_out") return "Sign in to start a trial.";
  if (access === "unavailable") return "This server can’t save trials, so none can be started.";
  return "Real models can’t be used yet.";
}

function refusal(code: string): string {
  switch (code) {
    case "case_assets_missing":
    case "case_assets_invalid":
      return "The trial wasn’t started, because the approved case files aren’t available on this server.";
    case "storage_unavailable":
      return "The trial wasn’t started, because it can’t be saved right now. Try again in a moment.";
    case "tribunal_busy":
      return "Another trial is running. Try again when it has finished.";
    case "try_again":
      return "Your other trial has just finished. Start again if you still want a new one.";
    default:
      return "The trial wasn’t started, because of a problem on the server. Try again in a moment.";
  }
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
    case "starting":
      return <StatusMessage kind="loading">Starting the trial…</StatusMessage>;
    case "not-started":
      return <StatusMessage kind="error">{check.reason}</StatusMessage>;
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
