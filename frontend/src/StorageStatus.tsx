import { Button } from "./ui/Button";
import { StatusMessage } from "./ui/StatusMessage";
import { useRequest, type RequestState } from "./useRequest";

type Storage = "ready" | "not_configured" | "needs_migration";

async function checkStorage(signal: AbortSignal): Promise<Storage> {
  const response = await fetch("/api/storage", { signal });
  if (!response.ok) throw new Error(`Storage check returned ${response.status}`);
  const { status } = (await response.json()) as { status?: unknown };
  if (status !== "ready" && status !== "not_configured" && status !== "needs_migration") {
    throw new Error("Storage is unavailable");
  }
  return status;
}

export const useStorage = () => useRequest<Storage, HTMLElement>(checkStorage);

export const hasStorageProblem = (state: RequestState<Storage>) =>
  state.status === "error" || (state.status === "ready" && state.data === "needs_migration");

/** What stops trials from being saved, and what to do about it. */
export function StorageProblem({
  state,
  retry,
}: {
  state: RequestState<Storage>;
  retry: () => void;
}) {
  if (state.status === "error") {
    return (
      <>
        <StatusMessage kind="error">
          Trial storage is unavailable, so trials can’t be saved. Sample results still work.
        </StatusMessage>
        <Button onClick={retry}>Check storage again</Button>
      </>
    );
  }
  if (state.status === "ready" && state.data === "needs_migration") {
    return (
      <StatusMessage kind="error">
        New trials and judgments can’t be saved, because the database setup isn’t finished. Run the
        migrations described in the README.
      </StatusMessage>
    );
  }
  return null;
}

/** One quiet sentence for the footer while there is nothing to do. */
export function storageNote(state: RequestState<Storage>): string {
  if (state.status !== "ready") return "";
  if (state.data === "ready") return "Trial storage is ready.";
  if (state.data === "not_configured") {
    return "Trials can’t be saved on this server yet, because it has no database.";
  }
  return "";
}
