/** In the reader's own time zone, which is always named. */
const local = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "long",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZoneName: "short",
});
const exact = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "long",
  timeStyle: "medium",
  timeZone: "UTC",
});

export const formatDate = (iso: string) => local.format(new Date(iso));
const precise = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "long",
  timeStyle: "medium",
});
/** With seconds, to tell trials apart that started in the same minute. */
export const formatPrecisely = (iso: string) => precise.format(new Date(iso));
/** The same moment for everyone, to compare with other records. */
export const formatUtc = (iso: string) => `${exact.format(new Date(iso))} UTC`;

const count = (value: number, unit: string) => `${value} ${unit}${value === 1 ? "" : "s"}`;

export function formatDuration(ms: number): string {
  if (ms < 59_950) return count(Math.round(ms / 100) / 10, "second");
  const seconds = Math.round(ms / 1000);
  const rest = seconds % 60;
  const minutes = count(Math.floor(seconds / 60), "minute");
  return rest ? `${minutes} ${count(rest, "second")}` : minutes;
}

/** The exact amount, without needless zeros. */
export function formatUsd(amount: string): string {
  const [whole, fraction = ""] = Number(amount).toFixed(8).split(".");
  return `$${whole}.${fraction.replace(/0+$/, "").padEnd(2, "0")}`;
}

const SMALLEST = 0.0001;

/** Four decimals, for summaries. A small charge must never look like zero. */
function formatShort(amount: string): string {
  const value = Number(amount);
  if (value > 0 && value < SMALLEST) return `Less than ${formatUsd(String(SMALLEST))}`;
  return formatUsd(value.toFixed(4));
}

/** For amounts calculated beforehand, where more digits would promise too much. */
export const formatRoughly = formatShort;
/** Rounded up, so that a reservation never looks smaller than it is. */
export const formatReserved = (amount: string) =>
  formatUsd(String(Math.ceil(Number((Number(amount) * 10_000).toFixed(4))) / 10_000));

type Cost = { known_usd: string; complete: boolean } | null;

/** For summaries. Never shows an unknown cost as zero, or a simulated trial as if it was paid. */
export function formatCost(cost: Cost): string {
  if (!cost || cost.complete) return cost ? formatShort(cost.known_usd) : formatExactCost(cost);
  // Rounded down, because more isn't known.
  const known = Math.floor(Number((Number(cost.known_usd) * 10_000).toFixed(4))) / 10_000;
  return formatExactCost(known > 0 ? { ...cost, known_usd: String(known) } : cost);
}

/** The same with every digit, for execution details. */
export function formatExactCost(cost: Cost): string {
  if (!cost) return "Nothing was spent";
  if (cost.complete) return formatUsd(cost.known_usd);
  return Number(cost.known_usd) > 0 ? `At least ${formatUsd(cost.known_usd)}` : "Not yet known";
}

export const UNCONFIRMED = "Some charges have not yet been confirmed";
