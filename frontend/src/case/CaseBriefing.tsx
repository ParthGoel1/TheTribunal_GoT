import { Button } from "../ui/Button";
import { Panel } from "../ui/Panel";
import { StatusMessage } from "../ui/StatusMessage";
import { useRequest } from "../useRequest";
import "../ui/layout.css";
import "./case.css";
import {
  CaseLoadError,
  loadCase,
  type CaseBriefingData,
  type CaseProblem,
  type Profile,
} from "./case";
import { ProfileCard } from "./ProfileCard";
import { SectionContent } from "./SectionContent";

const problemText: Record<CaseProblem, string> = {
  missing:
    "The case files aren’t installed on this server. Once the approved files are added, try again.",
  invalid:
    "The case files don’t match the approved version, so they aren’t shown. Restore the approved files, then try again.",
  failed: "The case couldn’t be loaded. Check your connection, then try again.",
};

export function CaseBriefing() {
  const { state, retry, container } = useRequest<CaseBriefingData, HTMLElement>(loadCase);

  if (state.status === "ready") return <Briefing data={state.data} />;

  const problem =
    state.status === "error" && state.error instanceof CaseLoadError
      ? state.error.problem
      : "failed";
  return (
    <div className="case">
      <Panel title="The case" ref={container}>
        {state.status === "loading" ? (
          <StatusMessage kind="loading">Loading the case…</StatusMessage>
        ) : (
          <>
            <StatusMessage kind="error">{problemText[problem]}</StatusMessage>
            <Button onClick={retry}>Try again</Button>
          </>
        )}
      </Panel>
    </div>
  );
}

function Briefing({ data }: { data: CaseBriefingData }) {
  const { charge_sheet: sheet, profiles } = data;
  const judges = profiles.filter((profile) => profile.kind === "judge");
  return (
    <div className="case">
      <section className="case-question" aria-labelledby="case-title">
        <h2 id="case-title">{sheet.title}</h2>
        {sheet.subtitle && <p className="subtitle">{sheet.subtitle}</p>}
        <p className="question">{data.question}</p>
      </section>

      <div className="case-sections">
        {sheet.sections.map((section) =>
          section.heading ? (
            <Panel key={section.heading} title={section.heading} level={3}>
              <SectionContent section={section} />
            </Panel>
          ) : (
            <Panel key="record" title="Case record" level={3}>
              <SectionContent
                section={{
                  ...section,
                  rows: section.rows.filter(([field]) => field !== "Question"),
                }}
              />
            </Panel>
          ),
        )}
      </div>

      <section aria-labelledby="advocates-title">
        <h2 id="advocates-title">The advocates</h2>
        <div className="sides">
          <Side name="Defence" side="defence" profiles={profiles} />
          <Side name="Prosecution" side="prosecution" profiles={profiles} />
        </div>
      </section>

      <section aria-labelledby="judges-title">
        <h2 id="judges-title">The judges</h2>
        <p className="subtitle">Each judge decides alone, using a different principle.</p>
        <div className="judges">
          {judges.map((judge) => (
            <ProfileCard key={judge.role_id} profile={judge.asset} level={3} />
          ))}
        </div>
      </section>

      <p className="case-version">
        Case {data.case_id}, version <code>{data.snapshot_hash.slice(0, 12)}</code>
      </p>
    </div>
  );
}

type SideProps = { name: string; side: "defence" | "prosecution"; profiles: Profile[] };

function Side({ name, side, profiles }: SideProps) {
  const headingId = `${side}-title`;
  return (
    <section className={`side side-${side}`} aria-labelledby={headingId}>
      <h3 id={headingId}>{name}</h3>
      {profiles
        .filter((profile) => profile.side === side)
        .map((profile) => (
          <ProfileCard key={profile.role_id} profile={profile.asset} level={4} />
        ))}
    </section>
  );
}
