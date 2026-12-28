import type { ReactNode } from "react";
import { formatDuration, formatReserved, formatRoughly, formatUsd } from "../format";
import type { Attempt, CallCost } from "./trial";

type PaidAttempt = Attempt & { cost: CallCost };

/** What was asked, used and charged in each paid call. Simulated calls have nothing to show. */
export function CallDetails({ name, attempts }: { name: string; attempts: Attempt[] }) {
  const paid = attempts.filter((attempt): attempt is PaidAttempt => Boolean(attempt.cost));
  if (paid.length === 0) return null;
  return (
    <details className="calls">
      <summary>Call details of {name}</summary>
      {paid.map((attempt) => (
        <dl key={attempt.number} aria-label={`Attempt ${attempt.number}`}>
          {paid.length > 1 && <Item name="Attempt">{attempt.number}</Item>}
          <Item name="Actual cost">{actualCost(attempt.cost)}</Item>
          <Item name="Estimated before the call">{foreseen(attempt.cost)}</Item>
          <Item name="Provider">{attempt.provider_name ?? "Unknown"}</Item>
          <Item name="Model that answered">{attempt.returned_model ?? "Unknown"}</Item>
          <Item name="Tokens">{tokens(attempt)}</Item>
          <Item name="How the reply ended">{ending(attempt.finish_reason)}</Item>
          <Item name="Time">
            {attempt.latency_ms == null ? "Unknown" : formatDuration(attempt.latency_ms)}
          </Item>
          <Item name="Requested settings">{settings(attempt.requested_settings)}</Item>
          <Item name="Provider’s reference">{attempt.provider_request_id ?? "Unknown"}</Item>
        </dl>
      ))}
    </details>
  );
}

function Item({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function actualCost({ usd, status, maximum_usd }: CallCost): string {
  if (usd === null) {
    if (maximum_usd === null) return "Unknown";
    return `Unknown. The ${formatReserved(maximum_usd)} reserved for it counts until it is known.`;
  }
  if (status === "not_sent") return "Nothing, because it was never sent";
  const origin = status === "corrected" ? "corrected later" : "as the provider reported it";
  return `${formatUsd(usd)}, ${origin}`;
}

export function foreseen(cost: { estimated_usd: string | null; maximum_usd: string | null }) {
  if (cost.estimated_usd === null || cost.maximum_usd === null) return "Not calculated";
  return `${formatRoughly(cost.estimated_usd)}, with ${formatReserved(cost.maximum_usd)} reserved`;
}

const number = new Intl.NumberFormat("en-US");
export const count = (value: number) => number.format(value);

function tokens({ input_tokens, output_tokens, reasoning_tokens }: Attempt): string {
  if (input_tokens == null && output_tokens == null) return "Unknown";
  const show = (value?: number | null) => (value == null ? "unknown" : number.format(value));
  const reasoning = reasoning_tokens
    ? ` (${number.format(reasoning_tokens)} of them for reasoning)`
    : "";
  return `${show(input_tokens)} read, ${show(output_tokens)} written${reasoning}`;
}

function ending(reason?: string | null): string {
  if (!reason) return "Unknown";
  if (reason === "stop") return "Complete";
  if (reason === "length") return "Reached its length limit";
  return reason;
}

function settings(asked: Attempt["requested_settings"]): string {
  if (!asked) return "Unknown";
  const parts = [`Up to ${number.format(asked.max_output_tokens)} tokens`];
  if (asked.temperature !== null) parts.push(`temperature ${asked.temperature}`);
  if (asked.reasoning?.effort) parts.push(`${asked.reasoning.effort} reasoning effort`);
  if (asked.reasoning?.max_tokens) {
    parts.push(`up to ${number.format(asked.reasoning.max_tokens)} tokens of reasoning`);
  }
  return parts.join(", ");
}
