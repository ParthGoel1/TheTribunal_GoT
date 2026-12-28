import { createContext } from "react";
import { callApi } from "../api";

export type Reviewer = { label: string; role: "owner" | "reviewer" };
export type Session =
  | { status: "signed_in"; reviewer: Reviewer }
  | { status: "signed_out" | "unavailable"; reviewer: null };

/** Called when the server no longer accepts the session. */
export const SessionEnd = createContext<() => void>(() => {});

export async function loadSession(signal?: AbortSignal): Promise<Session> {
  return asSession(await callApi("/api/session", { signal }));
}

export async function signIn(code: string): Promise<Session> {
  const session = asSession(await callApi("/api/session", { method: "POST", body: { code } }));
  if (session.status !== "signed_in") throw new Error("Unexpected sign-in reply");
  return session;
}

export async function signOut(): Promise<void> {
  await callApi("/api/session", { method: "DELETE" });
}

function asSession(body: unknown): Session {
  const session = body as Partial<Session> | null;
  const known =
    session?.status === "signed_in"
      ? typeof session.reviewer?.label === "string"
      : session?.status === "signed_out" || session?.status === "unavailable";
  if (!known) throw new Error("Unexpected session");
  return session as Session;
}
