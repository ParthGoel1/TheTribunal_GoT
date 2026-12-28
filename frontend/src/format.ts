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

/** For amounts calculated beforehand, where more digits would promise too much. */
export const formatRoughly = (amount: string) => formatUsd(Number(amount).toFixed(4));
/** Rounded up, so that a reservation never looks smaller than it is. */
export const formatReserved = (amount: string) =>
  formatUsd(String(Math.ceil(Number((Number(amount) * 10_000).toFixed(4))) / 10_000));

type Cost = { known_usd: string; complete: boolean } | null;

/** Never shows an unknown cost as zero, or a simulated trial as if it had been paid for. */
export function formatCost(cost: Cost): string {
  if (!cost) return "Nothing was spent";
  const amount = formatUsd(cost.known_usd);
  return cost.complete ? amount : `At least ${amount}`;
}
