import { useId, useRef, useState } from "react";
import { participants, roleNames } from "../setup/roles";
import { Button } from "../ui/Button";
import { Reader } from "../ui/Reader";
import { JudgmentText } from "./ResultText";
import type { JudgeRole, Trial } from "./trial";
import { judgesOf } from "./trialParts";
import { outcomeNote, roleState } from "./wording";
import { modelName } from "../models";

type JudgmentsProps = { trial: Trial; tag?: string };

/** Three separate verdicts beside each other, and below them the complete reasoning. */
export function Judgments({ trial, tag }: JudgmentsProps) {
  const judges = judgesOf(trial);
  const [active, setActive] = useState<string | null>(judges[0]?.role_id ?? null);
  const section = useRef<HTMLElement>(null);

  const read = (id: string) => {
    if (active !== null) setActive(id);
    // The text is only shown after the change, so wait for it.
    requestAnimationFrame(() => {
      const text = section.current?.querySelector<HTMLElement>(`[data-entry="${id}"]`);
      (active === null ? text : text?.closest(".reader"))?.scrollIntoView?.();
      text?.focus({ preventScroll: true });
    });
  };

  return (
    <section id="judgments" className="trial-part" aria-labelledby="judgments-title" ref={section}>
      <h3 id="judgments-title">Judgments</h3>
      <p className="part-lead">
        {trial.status === "failed"
          ? "This trial has no complete set of verdicts. What was saved is shown as it is."
          : "Each judgment stands alone. Tribunal doesn’t combine them."}
      </p>
      <div className="bench">
        {judges.map((judge) => (
          <Seat key={judge.role_id} judge={judge} trial={trial} tag={tag} onRead={read} />
        ))}
      </div>
      <Reader
        label="Complete reasoning"
        className="reader-of-three"
        active={active}
        onChange={setActive}
        oneAtATime="One judge at a time"
        together="All three together"
        entries={judges.map((judge) => ({
          id: judge.role_id,
          tab: (
            <>
              <strong>{roleNames[judge.role_id]}</strong>
              <span className="tab-detail">{participants[judge.role_id]!.framework}</span>
              <span className="tab-verdict">{judge.output?.verdict ?? "No judgment"}</span>
            </>
          ),
          content: <JudgmentText judge={judge} trial={trial} tag={tag} />,
        }))}
      />
    </section>
  );
}

type SeatProps = JudgmentsProps & { judge: JudgeRole; onRead: (id: string) => void };

/** Every line has its own row across the three seats, so nothing can push a verdict out of place. */
function Seat({ judge, trial, tag, onRead }: SeatProps) {
  const headingId = useId();
  const { name, framework, basis } = participants[judge.role_id]!;
  return (
    <section className="seat" aria-labelledby={headingId}>
      <SeatArch />
      <h4 id={headingId}>{name}</h4>
      <div className="seat-framework">
        <p>{framework}</p>
        <p className="note">{basis}</p>
      </div>
      {judge.output ? (
        <p className="verdict">{judge.output.verdict}</p>
      ) : (
        <p className="verdict verdict-missing">{roleState(judge, trial).text}</p>
      )}
      <p className="model">{modelName(judge.model)}</p>
      <div className="seat-note">
        {tag && <span className="tag">{tag}</span>}
        <span>{outcomeNote(judge)}</span>
      </div>
      <Button kind="secondary" onClick={() => onRead(judge.role_id)}>
        {judge.output ? "Read" : "See"} {name}’s {judge.output ? "reasoning" : "outcome"}
      </Button>
    </section>
  );
}

/** The arch of the chamber, stretched over the width of a seat. */
function SeatArch() {
  return (
    <svg className="seat-arch" viewBox="0 0 400 60" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0 60C0 36 130 24 200 1C270 24 400 36 400 60" />
    </svg>
  );
}
