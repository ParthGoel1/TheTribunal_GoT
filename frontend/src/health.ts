export async function checkHealth(signal: AbortSignal): Promise<void> {
  const response = await fetch("/api/health", { signal });
  if (!response.ok) throw new Error(`Health check returned ${response.status}`);
  const body: unknown = await response.json();
  const isHealthy =
    typeof body === "object" && body !== null && "status" in body && body.status === "ok";
  if (!isHealthy) throw new Error("Unexpected health response");
}
