import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, isSignedOut } from "../api";
import { formatDate } from "../format";
import { Button } from "../ui/Button";
import { StatusMessage } from "../ui/StatusMessage";
import {
  humanVerdicts,
  lengthOf,
  MAX_REASONING,
  saveJudgment,
  type HumanJudgment,
  type HumanVerdict,
  type StoredTrial,
} from "./trials";

type Draft = { verdict: HumanVerdict | null; reasoning: string };

/** Input that isn't saved yet, by trial. It's only in memory, so it's gone when the tab closes. */
const drafts = new Map<string, Draft>();
export const clearDrafts = () => drafts.clear();

type YourJudgmentProps = {
  trial: Pick<StoredTrial, "id" | "status" | "question" | "simulated" | "human_judgment">;
};

/** The person's own answer to the question of the case. Nothing here suggests one. */
export function YourJudgment({ trial }: YourJudgmentProps) {
  const [saved, setSaved] = useState(trial.human_judgment);
  const [mode, setMode] = useState<"form" | "saved" | "skipped">(
    trial.human_judgment && !drafts.has(trial.id) ? "saved" : "form",
  );
  const [justSaved, setJustSaved] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const change = (next: typeof mode, isNew = false) => {
    setMode(next);
    setJustSaved(isNew);
    // The control that was used has disappeared, so continue at the top of the section.
    heading.current?.focus();
  };

  const canJudge = trial.status !== "failed";
  return (
    <section
      id="your-judgment"
      className={canJudge ? "your-judgment on-damson" : "trial-part"}
      aria-labelledby="your-judgment-title"
    >
      <h3 id="your-judgment-title" tabIndex={-1} ref={heading}>
        Your judgment
      </h3>
      {!canJudge ? (
        <p className="part-lead">
          A judgment needs three verdicts to weigh, and this trial has no complete set. You can
          judge any trial that was completed.
        </p>
      ) : (
        <>
          <p className="judgment-question">{trial.question}</p>
          {mode === "form" && (
            <JudgmentForm
              trialId={trial.id}
              saved={saved}
              onSaved={(judgment) => {
                setSaved(judgment);
                change("saved", true);
              }}
              onLeave={() => change(saved ? "saved" : "skipped")}
            />
          )}
          {mode === "saved" && saved && (
            <SavedJudgment judgment={saved} isNew={justSaved} onEdit={() => change("form")} />
          )}
          {mode === "skipped" && (
            <>
              <StatusMessage kind="skipped">You skipped this. Nothing was saved.</StatusMessage>
              <Button onClick={() => change("form")}>Give your judgment</Button>
            </>
          )}
        </>
      )}
    </section>
  );
}

type SavedJudgmentProps = { judgment: HumanJudgment; isNew: boolean; onEdit: () => void };

function SavedJudgment({ judgment, isNew, onEdit }: SavedJudgmentProps) {
  const { verdict, reasoning, created_at, updated_at } = judgment;
  return (
    <div className="judgment-saved">
      {isNew && <StatusMessage kind="success">Your judgment is saved.</StatusMessage>}
      <p className="judgment-verdict">{verdict}</p>
      {reasoning ? (
        <blockquote>{reasoning}</blockquote>
      ) : (
        <p className="note">You gave no reasoning.</p>
      )}
      <p className="note">
        Saved on <time dateTime={created_at}>{formatDate(created_at)}</time>.
        {updated_at !== created_at && (
          <>
            {" "}
            Last changed on <time dateTime={updated_at}>{formatDate(updated_at)}</time>.
          </>
        )}{" "}
        Only you can see it.
      </p>
      <Button kind="secondary" onClick={onEdit}>
        Edit judgment
      </Button>
    </div>
  );
}

type JudgmentFormProps = {
  trialId: string;
  saved: HumanJudgment | null;
  onSaved: (judgment: HumanJudgment) => void;
  /** Leaves the form without saving. */
  onLeave: () => void;
};

function JudgmentForm({ trialId, saved, onSaved, onLeave }: JudgmentFormProps) {
  const start: Draft = { verdict: saved?.verdict ?? null, reasoning: saved?.reasoning ?? "" };
  const [{ verdict, reasoning }, setDraft] = useState(() => drafts.get(trialId) ?? start);
  const [state, setState] = useState<"idle" | "unchosen" | "saving">("idle");
  const [problem, setProblem] = useState<string | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const saving = state === "saving";
  const changed = verdict !== start.verdict || reasoning !== start.reasoning;
  const excess = lengthOf(reasoning) - MAX_REASONING;
  const enter = (part: Partial<Draft>) => {
    if (saving) return;
    const next = { verdict, reasoning, ...part };
    drafts.set(trialId, next);
    setDraft(next);
    setState("idle");
  };

  useEffect(() => {
    if (!changed) return;
    const ask = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [changed]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (saving) return;
    if (verdict === null) {
      setState("unchosen");
      form.current?.querySelector("input")?.focus();
      return;
    }
    if (excess > 0) {
      form.current?.querySelector("textarea")?.focus();
      return;
    }
    setState("saving");
    setProblem(null);
    try {
      const judgment = await saveJudgment(trialId, {
        verdict,
        reasoning: reasoning.trim() ? reasoning : null,
      });
      drafts.delete(trialId);
      if (mounted.current) onSaved(judgment);
    } catch (error) {
      if (!mounted.current) return;
      setState("idle");
      setProblem(explain(error));
    }
  };

  return (
    <form className="judgment-form" ref={form} onSubmit={(event) => void submit(event)} noValidate>
      <fieldset aria-describedby={state === "unchosen" ? "verdict-problem" : undefined}>
        <legend>Your answer</legend>
        <div className="answers">
          {humanVerdicts.map((option) => (
            <label key={option}>
              <input
                type="radio"
                name="human-verdict"
                checked={verdict === option}
                onChange={() => enter({ verdict: option })}
              />
              {option}
            </label>
          ))}
        </div>
      </fieldset>
      {state === "unchosen" && (
        <div id="verdict-problem">
          <StatusMessage kind="error">Choose one of the three answers first.</StatusMessage>
        </div>
      )}
      <div className="field">
        <label htmlFor="human-reasoning">Your reasoning (optional)</label>
        <textarea
          id="human-reasoning"
          rows={5}
          value={reasoning}
          readOnly={saving}
          aria-invalid={excess > 0 || undefined}
          aria-describedby="reasoning-note"
          onChange={(event) => enter({ reasoning: event.target.value })}
        />
        <p id="reasoning-note">
          {excess > 0
            ? `${excess} ${excess === 1 ? "character" : "characters"} too many. The limit is ${MAX_REASONING}.`
            : "Only you can see it. It doesn’t change what the AI wrote."}
        </p>
      </div>
      <div className="judgment-actions">
        <Button type="submit">Save judgment</Button>
        <Button
          kind="secondary"
          onClick={() => {
            if (saving) return;
            drafts.delete(trialId);
            onLeave();
          }}
        >
          {saved ? "Cancel" : "Skip for now"}
        </Button>
      </div>
      {saving && <StatusMessage kind="loading">Saving your judgment…</StatusMessage>}
      {problem && <StatusMessage kind="error">{problem}</StatusMessage>}
    </form>
  );
}

function explain(error: unknown): string {
  if (isSignedOut(error)) {
    return "Your session has ended, so your judgment wasn’t saved. Sign in again in another tab, then save here.";
  }
  if (error instanceof ApiError) {
    switch (error.code) {
      case "storage_unavailable":
        return "Trial storage is unavailable, so your judgment wasn’t saved. Your input is still here. Try again in a moment.";
      case "trial_not_completed":
        return "This trial isn’t complete, so it can’t be judged.";
      case "trial_not_found":
        return "Your judgment wasn’t saved, because this trial isn’t available to you.";
    }
    return "Your judgment wasn’t saved. Your input is still here. Try again in a moment.";
  }
  return "The connection was lost. It may not have been saved. Saving again is safe.";
}
