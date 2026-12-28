import type { ReactNode } from "react";
import { StatusIcon } from "../ui/StatusMessage";
import type { Asset, CaseBriefingData, Section } from "./case";
import { ProfileCard } from "./ProfileCard";
import { SectionContent } from "./SectionContent";
import "./case.css";

const FACTS = "Agreed factual record";
const QUESTIONS = "Open questions";
const RULES = "Rules for using evidence";
const EXCLUDED = "Not allowed as evidence";

/** The parts of the record, in reading order. */
export const caseParts = [
  { id: "case-overview", name: "Overview" },
  { id: "case-facts", name: "Agreed facts" },
  { id: "case-questions", name: "Open questions" },
  { id: "case-evidence", name: "Evidence rules" },
  { id: "case-participants", name: "Participants" },
] as const;

type CaseRecordProps = {
  data: CaseBriefingData;
  /** Rows of the case table that are already shown above. */
  shown?: string[];
  onOpenProfile?: (profile: Asset) => void;
};

/**
 * The official case, complete and in its own words. The briefing and the drawer of a trial both use
 * it, so there is only one presentation of the record.
 */
export function CaseRecord({ data, shown = [], onOpenProfile }: CaseRecordProps) {
  const { sections } = data.charge_sheet;
  const find = (heading: string) => sections.find((section) => section.heading === heading);
  const placed = [FACTS, QUESTIONS, RULES, EXCLUDED];
  // Whatever has no place of its own still appears, so a new version of the case can't lose text.
  const others = sections.filter(({ heading }) => !heading || !placed.includes(heading));
  const [facts, questions, rules, excluded] = placed.map(find);
  return (
    <div className="case-record">
      <Part id="case-overview" title="Case overview">
        <div className="case-split">
          {others.map((section) => (
            <div key={section.heading ?? "record"}>
              {section.heading && <h4>{section.heading}</h4>}
              <SectionContent section={{ ...section, rows: without(section.rows, shown) }} />
            </div>
          ))}
        </div>
      </Part>

      {facts && (
        <Part id="case-facts" title={FACTS}>
          <SectionContent section={facts} list="numbered" />
        </Part>
      )}

      {questions && (
        <Part id="case-questions" title={QUESTIONS}>
          <SectionContent section={questions} list="questions" />
        </Part>
      )}

      {(rules || excluded) && (
        <Part id="case-evidence" title="Evidence rules">
          <div className="case-split">
            {rules && (
              <div>
                <h4>{RULES}</h4>
                <SectionContent section={rules} />
              </div>
            )}
            {excluded && (
              <div className="case-excluded">
                <h4>
                  <StatusIcon kind="skipped" />
                  {EXCLUDED}
                </h4>
                <SectionContent section={excluded} />
              </div>
            )}
          </div>
        </Part>
      )}

      <Part id="case-participants" title="Participants">
        <div className="sides">
          <Side name="Defence" side="defence" data={data} onOpenProfile={onOpenProfile} />
          <Side name="Prosecution" side="prosecution" data={data} onOpenProfile={onOpenProfile} />
        </div>
        <section className="case-judges" aria-labelledby="case-judges-title">
          <h4 id="case-judges-title">Judges</h4>
          <p className="subtitle">Each judge decides alone, using a different principle.</p>
          <div className="judges">
            {data.profiles
              .filter((profile) => profile.kind === "judge")
              .map(({ role_id, asset }) => (
                <ProfileCard
                  key={role_id}
                  profile={asset}
                  level={5}
                  onOpen={onOpenProfile && (() => onOpenProfile(asset))}
                />
              ))}
          </div>
        </section>
      </Part>

      <details className="case-version">
        <summary>Version details</summary>
        <dl>
          <div>
            <dt>Case</dt>
            <dd>{data.case_id}</dd>
          </div>
          <div>
            <dt>Snapshot of the case and profiles (SHA-256)</dt>
            <dd>
              <code>{data.snapshot_hash}</code>
            </dd>
          </div>
        </dl>
      </details>
    </div>
  );
}

const without = (rows: Section["rows"], fields: string[]) => {
  const left = rows.filter(([field]) => field === undefined || !fields.includes(field));
  return left.length > 1 ? left : []; // Never a table of column headings alone.
};

function Part({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} className="case-part" aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`}>{title}</h3>
      {children}
    </section>
  );
}

type SideProps = Pick<CaseRecordProps, "data" | "onOpenProfile"> & {
  name: string;
  side: "defence" | "prosecution";
};

function Side({ name, side, data, onOpenProfile }: SideProps) {
  const headingId = `case-${side}-title`;
  return (
    <section className={`side side-${side}`} aria-labelledby={headingId}>
      <h4 id={headingId}>{name}</h4>
      {data.profiles
        .filter((profile) => profile.side === side)
        .map(({ role_id, asset }) => (
          <ProfileCard
            key={role_id}
            profile={asset}
            level={5}
            onOpen={onOpenProfile && (() => onOpenProfile(asset))}
          />
        ))}
    </section>
  );
}
