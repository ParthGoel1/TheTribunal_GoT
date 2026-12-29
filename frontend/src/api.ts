/** An error reported by the server, recognizable by its code. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly detail: Record<string, unknown> = {},
    readonly retryAfterSeconds: number | null = null,
  ) {
    super(`Request returned ${status} ${code}`);
  }
}

type Options = { method?: "GET" | "POST" | "PUT" | "DELETE"; body?: unknown; signal?: AbortSignal };

/** Calls the API. A refusal becomes an ApiError; a lost connection stays another error. */
export async function callApi(path: string, options: Options = {}): Promise<unknown> {
  const response = await request(path, options);
  return response.status === 204 ? null : response.json();
}

/** Gets a file and the name that the server gave it. */
export async function loadFile(path: string, signal: AbortSignal) {
  const response = await request(path, { signal });
  const header = response.headers.get("Content-Disposition") ?? "";
  const name = /filename="([^"]+)"/.exec(header)?.[1];
  if (!name) throw new Error("Unexpected file");
  return { name, content: await response.blob() };
}

async function request(path: string, options: Options): Promise<Response> {
  const { method = "GET", body, signal } = options;
  const response = await fetch(path, {
    method,
    signal,
    ...(body === undefined
      ? {}
      : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
  if (response.ok) return response;
  const answer = (await response.json().catch(() => null)) as {
    detail?: Record<string, unknown>;
  } | null;
  const detail = answer?.detail ?? {};
  const wait = Number(response.headers.get("Retry-After"));
  throw new ApiError(
    response.status,
    typeof detail.code === "string" ? detail.code : "",
    detail,
    wait > 0 ? wait : null,
  );
}

export const isSignedOut = (error: unknown) => error instanceof ApiError && error.status === 401;
