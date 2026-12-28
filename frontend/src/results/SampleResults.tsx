import { useEffect, useRef } from "react";
import type { Trial } from "./trial";
import { TrialView } from "./TrialView";

export function SampleResults({ trial }: { trial: Trial }) {
  const region = useRef<HTMLElement>(null);
  useEffect(() => region.current?.focus(), []);
  return (
    <section className="results" aria-labelledby="results-title" tabIndex={-1} ref={region}>
      <h2 id="results-title">Sample results</h2>
      <p className="sample-notice">
        This is placeholder text from a fake model. No AI was used, and the verdicts mean nothing
        about the case.
      </p>
      <TrialView trial={trial} tag="Sample" />
    </section>
  );
}
