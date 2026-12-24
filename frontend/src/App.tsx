import { useEffect, useState } from "react";
import { checkHealth } from "./health";

type HealthState = "loading" | "healthy" | "error";

export function App() {
  const [health, setHealth] = useState<HealthState>("loading");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const settle = (state: HealthState) => {
      if (!controller.signal.aborted) setHealth(state);
    };
    checkHealth(controller.signal).then(
      () => settle("healthy"),
      () => settle("error"),
    );
    return () => controller.abort();
  }, [attempt]);

  const retry = () => {
    setHealth("loading");
    setAttempt((current) => current + 1);
  };

  return (
    <main>
      <h1>Tribunal</h1>
      <p>Seven AI participants. Three independent judgments. One human decision.</p>
      <section aria-labelledby="service-heading">
        <h2 id="service-heading">Service status</h2>
        {health === "error" ? (
          <>
            <p role="alert">Service is unavailable. Check your connection, then try again.</p>
            <button type="button" onClick={retry}>
              Try again
            </button>
          </>
        ) : (
          <p role="status">{health === "loading" ? "Checking service…" : "Service is running"}</p>
        )}
      </section>
    </main>
  );
}
