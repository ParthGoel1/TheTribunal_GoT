import { useState } from "react";
import { roleNames } from "../setup/roles";
import { Button } from "../ui/Button";
import { Reader } from "../ui/Reader";
import { ArgumentText } from "./ResultText";
import type { AdvocateRole, Trial } from "./trial";
import { advocatesOf } from "./trialParts";

type ArgumentsProps = {
  trial: Trial;
  tag?: string;
  onShowCase?: () => void;
  /** Only these, while others are still being written. */
  advocates?: AdvocateRole[];
};

/** Two advocates for each side, in the same frame and the same order as in the case. */
export function Arguments({ trial, tag, onShowCase, advocates }: ArgumentsProps) {
  const shown = advocates ?? advocatesOf(trial);
  const [chosen, setChosen] = useState<string | null>(shown[0]?.role_id ?? null);
  return (
    <section id="arguments" className="trial-part" aria-labelledby="arguments-title">
      <h3 id="arguments-title">Advocate arguments</h3>
      <div className="ai-notice">
        <p>
          {tag
            ? "These are placeholder texts, not real arguments."
            : "AI wrote these arguments. Their claims can be wrong, so check them against the case record."}
        </p>
        {onShowCase && (
          <Button kind="secondary" onClick={onShowCase}>
            Check the case record
          </Button>
        )}
      </div>
      <Reader
        label="Advocates"
        className="reader-of-four"
        active={chosen}
        onChange={setChosen}
        oneAtATime="One advocate at a time"
        together="Both sides together"
        entries={shown.map((advocate) => ({
          id: advocate.role_id,
          className: `tab-${advocate.side}`,
          tab: (
            <>
              <span className="tab-side">
                {advocate.side === "defence" ? "Defence" : "Prosecution"}
              </span>
              <strong>{roleNames[advocate.role_id]}</strong>
              {!advocate.output && <span className="tab-detail">No argument</span>}
            </>
          ),
          content: <ArgumentText advocate={advocate} trial={trial} tag={tag} />,
        }))}
      />
    </section>
  );
}
