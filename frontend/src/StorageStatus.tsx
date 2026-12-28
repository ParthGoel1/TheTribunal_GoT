import { Button } from "./ui/Button";
import { StatusMessage } from "./ui/StatusMessage";
import { useRequest } from "./useRequest";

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

export function StorageStatus() {
  const { state, retry, container } = useRequest<Storage, HTMLDivElement>(checkStorage);
  return (
    <div ref={container} tabIndex={-1}>
      {state.status === "loading" && (
        <StatusMessage kind="loading">Checking trial storage…</StatusMessage>
      )}
      {state.status === "error" && (
        <>
          <StatusMessage kind="error">
            Trial storage is unavailable, so trials can’t be saved. Sample results still work.
          </StatusMessage>
          <Button onClick={retry}>Check storage again</Button>
        </>
      )}
      {state.status === "ready" && <StorageMessage storage={state.data} />}
    </div>
  );
}

function StorageMessage({ storage }: { storage: Storage }) {
  switch (storage) {
    case "ready":
      return <StatusMessage kind="success">Trial storage is ready</StatusMessage>;
    case "not_configured":
      return (
        <p className="note">
          Trials can’t be saved on this server yet, because it has no database. Sample results still
          work.
        </p>
      );
    case "needs_migration":
      return (
        <StatusMessage kind="error">
          Trials can’t be saved because the database setup isn’t finished. Run the migrations
          described in the README.
        </StatusMessage>
      );
  }
}
