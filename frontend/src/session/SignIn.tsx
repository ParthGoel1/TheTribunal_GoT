import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../api";
import { Button } from "../ui/Button";
import { Panel } from "../ui/Panel";
import { StatusMessage } from "../ui/StatusMessage";
import { signIn, type Session } from "./session";

type SignInProps = { notice?: string; onSignedIn: (session: Session) => void };

export function SignIn({ notice, onSignedIn }: SignInProps) {
  const [code, setCode] = useState("");
  const [missing, setMissing] = useState(false);
  const [checking, setChecking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const panel = useRef<HTMLElement>(null);
  // The page has just changed for a reason the person should hear about.
  useEffect(() => {
    if (notice) panel.current?.focus();
  }, [notice]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (checking) return;
    setProblem(null);
    if (!code.trim()) {
      setMissing(true);
      field.current?.focus();
      return;
    }
    setChecking(true);
    try {
      onSignedIn(await signIn(code));
    } catch (error) {
      setProblem(explain(error));
      setChecking(false);
      field.current?.focus();
    }
  };

  return (
    <Panel title="Reviewer sign-in" ref={panel}>
      {notice && <StatusMessage kind="waiting">{notice}</StatusMessage>}
      <p className="note">
        Sign in to read the case, run trials and see your earlier ones. Access codes come from the
        project owner.
      </p>
      <form className="sign-in" onSubmit={(event) => void submit(event)} noValidate>
        <div className="field">
          <label htmlFor="access-code">Access code</label>
          <input
            id="access-code"
            ref={field}
            type="password"
            autoComplete="current-password"
            maxLength={100}
            value={code}
            aria-invalid={missing || undefined}
            aria-describedby={missing ? "access-code-problem" : undefined}
            onChange={(event) => {
              setCode(event.target.value);
              setMissing(false);
            }}
          />
          {missing && (
            <p id="access-code-problem" className="field-problem">
              Enter your access code
            </p>
          )}
        </div>
        <Button type="submit">Sign in</Button>
        {checking && <StatusMessage kind="loading">Checking the code…</StatusMessage>}
        {problem && <StatusMessage kind="error">{problem}</StatusMessage>}
      </form>
    </Panel>
  );
}

function explain(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case "code_rejected":
        return "That access code isn’t valid. Check it, or ask the project owner for a new one.";
      case "too_many_attempts": {
        const minutes = Math.ceil((error.retryAfterSeconds ?? 900) / 60);
        return `Too many failed attempts. Try again in ${minutes} ${minutes === 1 ? "minute" : "minutes"}.`;
      }
      case "storage_unavailable":
        return "Sign-in isn’t available right now, because the server can’t reach its storage.";
    }
  }
  return "Sign-in didn’t work. Check your connection, then try again.";
}
