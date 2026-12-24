import { useEffect, useRef, useState } from "react";

export type RequestState<T> =
  { status: "loading" } | { status: "ready"; data: T } | { status: "error"; error: unknown };

/** Runs a request on mount and on retry. `load` must keep a stable identity. */
export function useRequest<T, E extends HTMLElement>(load: (signal: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<RequestState<T>>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const container = useRef<E>(null);

  useEffect(() => {
    const controller = new AbortController();
    const settle = (next: RequestState<T>) => {
      if (!controller.signal.aborted) setState(next);
    };
    load(controller.signal).then(
      (data) => settle({ status: "ready", data }),
      (error: unknown) => settle({ status: "error", error }),
    );
    return () => controller.abort();
  }, [load, attempt]);

  const retry = () => {
    setState({ status: "loading" });
    setAttempt((current) => current + 1);
    // The retry button is about to disappear, so keep focus in its container.
    container.current?.focus();
  };

  return { state, retry, container };
}
