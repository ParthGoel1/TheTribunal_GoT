import { useContext, useEffect, useState } from "react";
import { ApiError, isSignedOut } from "../api";
import { formatReserved, formatRoughly } from "../format";
import { SessionEnd } from "../session/session";
import { refusal } from "../trials/refusal";
import { StatusMessage } from "../ui/StatusMessage";
import { loadEstimate, type Estimate } from "./api";
import type { Assignments, Issue, Mode } from "./configuration";
import { issueText } from "./roles";

type Answer = { setup: string; estimate: Estimate | null; problem: string | null };

type CostEstimateProps = { mode: Mode; assignments: Assignments; complete: boolean };

/** What the chosen setup would cost. The server calculates it and sends nothing to a model. */
export function CostEstimate({ mode, assignments, complete }: CostEstimateProps) {
  const setup = JSON.stringify({ mode, assignments });
  const [answer, setAnswer] = useState<Answer | null>(null);
  const endSession = useContext(SessionEnd);

  useEffect(() => {
    if (!complete) return;
    const controller = new AbortController();
    loadEstimate(setup, controller.signal).then(
      (estimate) => {
        if (!controller.signal.aborted) setAnswer({ setup, estimate, problem: null });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        if (isSignedOut(error)) endSession();
        else setAnswer({ setup, estimate: null, problem: problemText(error) });
      },
    );
    return () => controller.abort();
  }, [setup, complete, endSession]);

  // An answer about another setup must never be shown beside this one.
  const current = complete && answer?.setup === setup ? answer : null;
  const estimate = current?.estimate;
  return (
    <section className="cost" aria-labelledby="cost-title">
      <h3 id="cost-title">Cost of this trial</h3>
      {!complete && <p>The cost appears once every role has a model that fits this version.</p>}
      {complete && !current && <p>Calculating…</p>}
      {current?.problem && <StatusMessage kind="error">{current.problem}</StatusMessage>}
      {estimate && (
        <>
          <dl>
            <div>
              <dt>Estimated cost</dt>
              <dd>{formatRoughly(estimate.estimated_usd)}</dd>
            </div>
            <div>
              <dt>Reserved from the budget</dt>
              <dd>{formatReserved(estimate.maximum_usd)}</dd>
            </div>
          </dl>
          <p>
            {estimate.synthetic
              ? "These amounts use invented prices, to show how costs will appear. A simulated trial costs nothing."
              : "The reserved amount is a cautious calculation with two full-length attempts for every role. A trial can’t start unless the budget covers it. The provider sets the real cost, which could be higher."}
          </p>
          {estimate.refusal && (
            <StatusMessage kind="error">{refusal(estimate.refusal)}</StatusMessage>
          )}
        </>
      )}
    </section>
  );
}

function problemText(error: unknown): string {
  const issues = error instanceof ApiError ? error.detail.issues : null;
  if (Array.isArray(issues)) return (issues as Issue[]).map(issueText).join(" ");
  return "The cost couldn’t be calculated right now.";
}
