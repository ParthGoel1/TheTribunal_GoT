import { useCallback, useEffect, useState } from "react";
import { loadSession, type Session } from "./session";

type State = Session | { status: "loading" | "failed"; reviewer: null };

/** Who is signed in. Asks once the service is known to be running. */
export function useSession(serviceIsReady: boolean) {
  const [session, setSession] = useState<State>({ status: "loading", reviewer: null });
  const [notice, setNotice] = useState<string>();
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!serviceIsReady) return;
    const controller = new AbortController();
    const settle = (next: State) => {
      if (!controller.signal.aborted) setSession(next);
    };
    loadSession(controller.signal).then(settle, () => settle({ status: "failed", reviewer: null }));
    return () => controller.abort();
  }, [serviceIsReady, attempt]);

  const change = useCallback((next: Session, reason?: string) => {
    setSession(next);
    setNotice(reason);
  }, []);
  const end = useCallback(
    () =>
      change({ status: "signed_out", reviewer: null }, "Your session has ended. Sign in again."),
    [change],
  );
  const retry = () => {
    setSession({ status: "loading", reviewer: null });
    setAttempt((current) => current + 1);
  };
  return { session, notice, change, end, retry };
}
