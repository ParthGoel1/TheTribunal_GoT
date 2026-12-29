import { useState } from "react";
import { Button } from "../ui/Button";
import { ButtonLink } from "../ui/ButtonLink";
import { Drawer } from "../ui/Drawer";
import { SectionNav } from "../ui/SectionNav";
import { StatusMessage } from "../ui/StatusMessage";
import { useRequest } from "../useRequest";
import {
  CaseLoadError,
  loadCase,
  type Asset,
  type CaseBriefingData,
  type CaseProblem,
} from "./case";
import { caseParts, CaseRecord } from "./CaseRecord";
import { FullProfile } from "./ProfileCard";

const problemText: Record<CaseProblem, string> = {
  missing:
    "The case files aren’t installed on this server. Once the approved files are added, try again.",
  invalid:
    "The case files don’t match the approved version, so they aren’t shown. Restore the approved files, then try again.",
  failed: "The case couldn’t be loaded. Check your connection, then try again.",
};

export function CaseBriefing() {
  const { state, retry, container } = useRequest<CaseBriefingData, HTMLElement>(loadCase);
  const problem =
    state.status === "error" && state.error instanceof CaseLoadError
      ? state.error.problem
      : "failed";
  return (
    <section className="page" aria-labelledby="case-title" tabIndex={-1} ref={container}>
      {state.status === "ready" ? (
        <Briefing data={state.data} />
      ) : (
        <>
          <h2 id="case-title">Case briefing</h2>
          {state.status === "loading" ? (
            <StatusMessage kind="loading">Loading the case…</StatusMessage>
          ) : (
            <>
              <StatusMessage kind="error">{problemText[problem]}</StatusMessage>
              <Button onClick={retry}>Try again</Button>
            </>
          )}
        </>
      )}
    </section>
  );
}

/** Rows that say who is judged and what happened. They move from the table to the top. */
const CONTEXT = ["Defendant", "Deceased", "What happened"];

function Briefing({ data }: { data: CaseBriefingData }) {
  const { charge_sheet: sheet } = data;
  const [open, setOpen] = useState<Asset | null>(null);
  const record = sheet.sections.find((section) => !section.heading)?.rows ?? [];
  const context = CONTEXT.flatMap((field) => record.filter(([name]) => name === field));
  return (
    <>
      <div className="case-opening">
        <div>
          <h2 id="case-title">{sheet.title}</h2>
          {sheet.subtitle && <p className="subtitle">{sheet.subtitle}</p>}
          <p className="question">{data.question}</p>
          <ButtonLink href="/new-trial">Configure a trial</ButtonLink>
        </div>
        {context.length > 0 && (
          <dl className="case-context">
            {context.map(([field, ...values]) => (
              <div key={field}>
                <dt>{field}</dt>
                <dd>{values.join(" ")}</dd>
              </div>
            ))}
          </dl>
        )}
      </div>
      {data.background && data.background.length > 0 && <Background text={data.background} />}
      <SectionNav label="Parts of the case" sections={caseParts} />
      <CaseRecord data={data} shown={["Question", ...CONTEXT]} onOpenProfile={setOpen} />
      {open && (
        <Drawer title={open.title} onClose={() => setOpen(null)}>
          <FullProfile profile={open} />
        </Drawer>
      )}
    </>
  );
}

/** An aid for readers. It stays outside the record, because the participants never see it. */
function Background({ text }: { text: string[] }) {
  return (
    <details className="background">
      <summary>New to Game of Thrones?</summary>
      <p className="note">
        This introduction only helps you find your way. It isn’t evidence, and the participants
        never see it.
      </p>
      {text.map((paragraph) => (
        <p key={paragraph}>{paragraph}</p>
      ))}
    </details>
  );
}
