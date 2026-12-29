import { formatReserved, formatRoughly } from "../format";
import type { Estimate } from "./api";

/** What a trial should cost and what is set aside for it, each explained in one line. */
export function PlannedCost({ estimate }: { estimate: Estimate }) {
  return (
    <dl>
      <div>
        <dt>Estimated cost</dt>
        <dd>{formatRoughly(estimate.estimated_usd)}</dd>
        <dd className="cost-note">How much this trial is expected to cost.</dd>
      </div>
      <div>
        <dt>Reserved amount</dt>
        <dd>{formatReserved(estimate.maximum_usd)}</dd>
        <dd className="cost-note">
          Money temporarily set aside for longer responses and possible retries. Unused amounts are
          released after the trial, except for unresolved charges.
        </dd>
      </div>
    </dl>
  );
}
