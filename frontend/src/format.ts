const dateFormat = (timeStyle: "short" | "medium") =>
  new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeStyle, timeZone: "UTC" });
const toTheMinute = dateFormat("short");
const toTheSecond = dateFormat("medium");

export const formatDate = (iso: string) => `${toTheMinute.format(new Date(iso))} UTC`;
/** Tells apart trials that started in the same minute. */
export const formatExactDate = (iso: string) => `${toTheSecond.format(new Date(iso))} UTC`;

const count = (value: number, unit: string) => `${value} ${unit}${value === 1 ? "" : "s"}`;

export function formatDuration(ms: number): string {
  if (ms < 59_950) return count(Math.round(ms / 100) / 10, "second");
  const seconds = Math.round(ms / 1000);
  const rest = seconds % 60;
  const minutes = count(Math.floor(seconds / 60), "minute");
  return rest ? `${minutes} ${count(rest, "second")}` : minutes;
}

type Cost = { known_usd: string; complete: boolean } | null;

/** Never shows an unknown cost as zero, or a simulated trial as if it had been paid for. */
export function formatCost(cost: Cost): string {
  if (!cost) return "Nothing was spent";
  const [whole, fraction = ""] = Number(cost.known_usd).toFixed(8).split(".");
  const amount = `$${whole}.${fraction.replace(/0+$/, "").padEnd(2, "0")}`;
  return cost.complete ? amount : `At least ${amount}`;
}
