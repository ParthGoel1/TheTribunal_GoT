import { useContext, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, isSignedOut } from "../api";
import { runSample, scenarios, type Scenario, type Trial } from "../results/trial";
import { Link, navigate } from "../router";
import { SessionEnd } from "../session/session";
import { refusal } from "../trials/refusal";
import { behaviors, startTrial, type Behavior } from "../trials/trials";
import { Button } from "../ui/Button";
import { StatusMessage } from "../ui/StatusMessage";
import { VersionPicture } from "./VersionPicture";
import { checkConfiguration, type ModelList } from "./api";
import {
  configurationIssues,
  versions,
  type Assignments,
  type Issue,
  type Mode,
} from "./configuration";
import { CostEstimate } from "./CostEstimate";
import { ModelSelect } from "./ModelSelect";
import { issueText, roleGroups, roleIds } from "./roles";
import type { Access } from "./TrialSetup";

type CheckState =
  | { status: "idle" | "blocked" | "checking" | "valid" | "failed" | "sampling" | "sample-failed" }
  | { status: "starting" }
  | { status: "not-started"; reason: string }
  | { status: "rejected"; issues: Issue[] };

const modes = Object.keys(versions) as Mode[];

type SetupFormProps = {
  list: ModelList;
  access: Access;
  /** Receives sample results, or null when they no longer match the setup. */
  onSample: (trial: Trial | null) => void;
};

export function SetupForm({ list, access, onSample }: SetupFormProps) {
  const usable = list.models.filter((model) => model.problem === null);
  const approved = Object.fromEntries(
    usable.map((model) => [model.id, model.underlying_model ?? model.id]),
  );
  const [mode, setMode] = useState<Mode>("single_model");
  // The approved assignments, unless one of their models can't be used at the moment.
  const defaults = list.default_assignments;
  const isApproved = (version: Mode) =>
    defaults && configurationIssues(version, defaults[version], approved).length === 0;
  const [sharedModel, setSharedModel] = useState(
    () => (isApproved("single_model") && defaults?.single_model[roleIds[0]!]) || usable[0]?.id || "",
  );
  const [ownModels, setOwnModels] = useState<Assignments>(() => {
    if (defaults && isApproved("seven_models")) return defaults.seven_models;
    const names = Object.keys(approved);
    const distinct = names.filter(
      (id, index) => names.findIndex((other) => approved[other] === approved[id]) === index,
    );
    return Object.fromEntries(roleIds.map((role, index) => [role, distinct[index] ?? ""]));
  });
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
            ...(list.synthetic ? { behavior } : {}),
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

  const canStart = access === "signed_in";
  const offersSamples = access !== "signed_in" && list.synthetic;

  return (
    <form ref={form} onSubmit={submit} noValidate className="setup-form">
      <div className="setup-choices">
        {list.synthetic && (
          <div className="setup-note">
            <p>
              <strong>Simulation mode.</strong> No AI is used here: a trial fills every role with
              placeholder responses and spends no money.
            </p>
            {canStart && (
              <p>
                Live trials that were saved earlier can still be opened from{" "}
                <Link href="/trials">Your trials</Link>.
              </p>
            )}
          </div>
        )}

        <fieldset>
          <legend>Version</legend>
          <div className="versions">
            {modes.map((version) => (
              <label key={version} className="version">
                <span className="version-choice">
                  <input
                    type="radio"
                    name="mode"
                    checked={mode === version}
                    onChange={() => change(() => setMode(version))}
                  />
                  <span>
                    <span className="version-number">{versions[version].number} </span>
                    <strong>{versions[version].name} </strong>
                    <span>{versions[version].hint}</span>
                  </span>
                </span>
                <VersionPicture mode={version} />
              </label>
            ))}
          </div>
        </fieldset>

        {!list.synthetic && isApproved(mode) && (
          <p className="setup-hint">
            Not sure which model to choose? The default selection has been tested with this case. You
            can start a trial without changing anything.
          </p>
        )}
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
                    detail={role.framework}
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
        {canStart && list.synthetic && (
          <div className="field">
            <label htmlFor="behavior">Simulation scenario</label>
            <select
              id="behavior"
              value={behavior}
              aria-describedby="behavior-note"
              onChange={(event) => change(() => setBehavior(event.target.value as Behavior))}
            >
              {behaviors.map(({ id, name }) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </select>
            <p id="behavior-note" className="setup-hint">
              Lets you see how Tribunal handles retries and failures.
            </p>
          </div>
        )}

        {canStart && (
          <details className="advanced">
            <summary>Advanced options{reuse && " (argument reuse is on)"}</summary>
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
          </details>
        )}
      </div>

      <div className="setup-start">
        {canStart ? (
          <CostEstimate mode={mode} assignments={assignments} complete={issues.length === 0} />
        ) : (
          offersSamples && (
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
          )
        )}
        <div className="setup-actions">
          {offersSamples && <Button onClick={showSample}>Show sample results</Button>}
          {!canStart && (
            <Button type="submit" kind="secondary">
              Check setup
            </Button>
          )}
          {canStart && (
            <Button aria-describedby="start-note" onClick={start}>
              {list.synthetic ? "Start simulated trial" : "Start paid trial"}
            </Button>
          )}
          <p id="start-note">{startNote(access, list.synthetic)}</p>
        </div>
        <CheckResult check={check} issues={issues} />
      </div>
    </form>
  );
}

function startNote(access: Access, synthetic: boolean): string {
  if (access === "signed_out") return "Sign in to start a trial.";
  if (access === "unavailable") return "This server can’t save trials, so none can be started.";
  return synthetic
    ? "Creates placeholder responses. The trial is saved, and it costs nothing."
    : "This asks real models and costs money.";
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
          The server didn’t accept this setup. {check.issues.map(issueText).join(" ")}
        </StatusMessage>
      );
  }
}
