import { useCallback } from "react";
import { ApiError } from "../api";
import { formatCost, formatDate, formatDuration, formatUtc, UNCONFIRMED } from "../format";
import { modelName } from "../models";
import { ParticipantRow, participantColumns } from "../results/ExecutionDetails";
import type { JudgeRole } from "../results/trial";
import { judgesOf } from "../results/trialParts";
import { Link } from "../router";
import { participants } from "../setup/roles";
import { versionName, type StoredTrial } from "../trials/trials";
import { Button } from "../ui/Button";
import { SectionNav } from "../ui/SectionNav";
import { StatusMessage } from "../ui/StatusMessage";
import { useRequest } from "../useRequest";
import "../results/results.css";
import "./compare.css";
import {
  busyWait,
  callsAtOnce,
  limits,
  loadPair,
  NotComparable,
  repeatedRoles,
  reusedRoles,
  sameConditions,
  schedulesDiffer,
  trialTokens,
  type Pair,
} from "./comparison";
import { ComparisonTable, type ComparedRow } from "./ComparisonTable";
import { PairedArguments, PairedJudgments, sameVerdict } from "./PairedTexts";

const comparedParts = [
  { id: "summary", name: "Summary" },
  { id: "judgments", name: "Judgments" },
  { id: "arguments", name: "Advocate arguments" },
  { id: "execution", name: "Execution details" },
] as const;

/** Two saved trials beside each other. Everything comes from their records; no model is asked. */
export function ComparisonPage({ ids }: { ids: [string, string] }) {
  const [one, other] = ids;
  const load = useCallback((signal: AbortSignal) => loadPair([one, other], signal), [one, other]);
  const { state, retry, container } = useRequest<Pair, HTMLElement>(load);
  return (
    <section
      className="page comparison"
      aria-labelledby="comparison-title"
      tabIndex={-1}
      ref={container}
    >
      <div className="trial-heading">
        <h2 id="comparison-title">Compare two trials</h2>
        {state.status === "ready" && (
          <span className={state.data.earlier.simulated ? "tag" : "tag tag-live"}>
            {state.data.earlier.simulated ? "Simulated" : "Live"}
          </span>
        )}
      </div>
      {state.status === "loading" && (
        <StatusMessage kind="loading">Loading both trials…</StatusMessage>
      )}
      {state.status === "error" && <Problem error={state.error} retry={retry} />}
      {state.status === "ready" && <Comparison pair={state.data} />}
    </section>
  );
}

function Problem({ error, retry }: { error: unknown; retry: () => void }) {
  const missing = error instanceof ApiError && error.status === 404;
  const final = missing || error instanceof NotComparable;
  return (
    <>
      <StatusMessage kind="error">
        {error instanceof NotComparable
          ? error.message
          : missing
            ? "These trials can’t both be opened. At least one of them isn’t in your history."
            : "The trials couldn’t be loaded. Check your connection, then try again."}
      </StatusMessage>
      {!final && <Button onClick={retry}>Try again</Button>}
      <p className="page-link">
        Choose two completed trials in <Link href="/trials">Your trials</Link>
      </p>
    </>
  );
}

function Comparison({ pair }: { pair: Pair }) {
  const { earlier, later } = pair;
  return (
    <>
      <p className="page-lead">
        {earlier.case_title === later.case_title && `${earlier.case_title}. `}
        These are the saved results of both trials. Tribunal doesn’t say which one is better.
      </p>
      {earlier.simulated && (
        <p className="sample-notice">
          A fake model wrote these placeholder texts. No AI was used, and the verdicts mean nothing
          about the case.
        </p>
      )}
      <SectionNav label="Parts of this comparison" sections={comparedParts} />

      <section id="summary" className="trial-part" aria-labelledby="summary-title">
        <h3 id="summary-title">Summary</h3>
        <ComparisonTable
          caption="Summary"
          heads={{
            earlier: <Open trial={earlier} name="earlier" />,
            later: <Open trial={later} name="later" />,
          }}
          rows={summary(pair)}
        />
        <Limits pair={pair} />
      </section>

      <section id="judgments" className="trial-part" aria-labelledby="judgments-title">
        <h3 id="judgments-title">Judgments</h3>
        <p className="part-lead">
          Each judgment stands alone. The judges of the two trials read different arguments, unless
          an argument was reused.
        </p>
        <ComparisonTable caption="Verdicts" rows={verdicts(pair)} />
        <PairedJudgments pair={pair} />
      </section>

      <section id="arguments" className="trial-part" aria-labelledby="arguments-title">
        <h3 id="arguments-title">Advocate arguments</h3>
        <p className="part-lead">
          {earlier.simulated
            ? "These are placeholder texts, not real arguments."
            : "AI wrote these arguments. Their claims can be wrong. Each trial’s own page leads to the case record."}
        </p>
        <PairedArguments pair={pair} />
      </section>

      <Execution pair={pair} />
    </>
  );
}

function Open({ trial, name }: { trial: StoredTrial; name: string }) {
  return (
    <Link href={`/trials/${trial.id}`} aria-label={`Open the ${name} trial`}>
      Open this trial
    </Link>
  );
}

function summary({ earlier, later }: Pair): ComparedRow[] {
  const row = (name: string, show: (trial: StoredTrial) => ComparedRow["earlier"]) => ({
    name,
    earlier: show(earlier),
    later: show(later),
  });
  return [
    row("Version", (trial) => versionName(trial.mode)),
    row("Models", models),
    row("Started", (trial) => (
      <time dateTime={trial.created_at}>{formatDate(trial.created_at)}</time>
    )),
    row("Time taken", (trial) =>
      trial.duration_ms === null ? "Unknown" : formatDuration(trial.duration_ms),
    ),
    row("Actual cost", (trial) =>
      trial.cost && !trial.cost.complete
        ? `${formatCost(trial.cost)}. ${UNCONFIRMED}.`
        : formatCost(trial.cost),
    ),
    row("Tokens", trialTokens),
    row("Second attempts", (trial) => repeatedRoles(trial).join(", ") || "None"),
    row("Reused arguments", (trial) => reusedRoles(trial).join(", ") || "None"),
    ...(earlier.simulated
      ? []
      : [
          row("Source of the results", (trial) =>
            trial.identity === "verified" ? "Confirmed" : "Not confirmed",
          ),
        ]),
  ];
}

function models({ roles }: StoredTrial) {
  const chosen = new Set(roles.map(({ model }) => model));
  return chosen.size === 1 ? modelName([...chosen][0]!) : `${chosen.size} different models`;
}

function Limits({ pair }: { pair: Pair }) {
  const found = limits(pair);
  return (
    <section className="limits" aria-labelledby="limits-title">
      <h4 id="limits-title">What limits this comparison</h4>
      <ul>
        {sameConditions(pair) && (
          <li>Both trials used the same case, prompts, answer format and model settings.</li>
        )}
        {schedulesDiffer(pair) && (
          <li>
            The calls were sent on different schedules. This can change the time a trial takes and
            whether it succeeds, but not what anyone was asked.
          </li>
        )}
        {found.map((note) => (
          <li key={note} className="limit">
            {note}
          </li>
        ))}
        <li>
          The same setup can give other answers each time. A difference between two trials doesn’t
          show that a model or a version is better.
        </li>
      </ul>
    </section>
  );
}

function verdicts({ earlier, later }: Pair): ComparedRow[] {
  const others = judgesOf(later);
  return judgesOf(earlier).map((judge, index) => {
    const other = others[index]!;
    const same = sameVerdict(judge, other);
    const { name, framework } = participants[judge.role_id]!;
    return {
      name,
      detail: (
        <>
          <span className="compared-detail">{framework}</span>
          <span className={same === "Same verdict" ? "compared-detail" : "tag tag-live"}>
            {same}
          </span>
        </>
      ),
      earlier: <Verdict judge={judge} />,
      later: <Verdict judge={other} />,
    };
  });
}

function Verdict({ judge }: { judge: JudgeRole }) {
  return (
    <>
      <span className="verdict">{judge.output?.verdict ?? "No judgment"}</span>{" "}
      <span className="compared-detail">{modelName(judge.model)}</span>
    </>
  );
}

function Execution({ pair }: { pair: Pair }) {
  const { earlier, later } = pair;
  const row = (name: string, show: (trial: StoredTrial) => string | null) => ({
    name,
    earlier: show(earlier) ?? "Unknown",
    later: show(later) ?? "Unknown",
  });
  const code = (name: string, show: (trial: StoredTrial) => string | null) => {
    const { earlier: one, later: other } = row(name, show);
    return { name, earlier: <code>{one}</code>, later: <code>{other}</code> };
  };
  return (
    <section id="execution" className="trial-part" aria-labelledby="execution-title">
      <h3 id="execution-title">Execution details</h3>
      <details className="execution">
        <summary>Each participant’s model, attempts, time, tokens and cost</summary>
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Participants in detail">
          <table>
            <thead>
              <tr>
                {["Trial", ...participantColumns].map((name) => (
                  <th key={name} scope="col">
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {earlier.roles.flatMap((role, index) => [
                <ParticipantRow key={`${role.role_id} 1`} role={role} trial={earlier} of="Earlier" />,
                <ParticipantRow
                  key={`${role.role_id} 2`}
                  role={later.roles[index]!}
                  trial={later}
                  of="Later"
                />,
              ])}
            </tbody>
          </table>
        </div>
      </details>
      <details className="execution">
        <summary>IDs and versions of both records</summary>
        <ComparisonTable
          caption="Records"
          rows={[
            code("Trial ID", (trial) => trial.id),
            row("Started", (trial) => formatUtc(trial.created_at)),
            row("List of approved models", (trial) => trial.allowlist_version),
            code("Snapshot of the case and prompts", (trial) => trial.snapshot_hash),
            code("Case", (trial) => trial.versions.case),
            code("Prompts", (trial) => trial.versions.prompts),
            code("Answer format", (trial) => trial.versions.output_format),
            code("Settings", (trial) => trial.versions.settings),
            row("Calls at the same time", callsAtOnce),
            row("Wait after a busy reply", busyWait),
          ]}
        />
      </details>
    </section>
  );
}
