// Invented content for tests. It contains no course material.
import type { Asset, CaseBriefingData, Profile, Section } from "./case";

const section = (heading: string | null, content: Partial<Section> = {}): Section => ({
  heading,
  text: null,
  items: [],
  rows: [],
  ...content,
});

const asset = (title: string, sections: Section[]): Asset => ({
  label: "LABEL",
  title,
  subtitle: `${title} subtitle`,
  sections,
});

const profile = (role_id: string, side: Profile["side"], title: string): Profile => ({
  role_id,
  kind: side ? "advocate" : "judge",
  side,
  asset: asset(title, [
    section(side ? "Task" : "Main focus", { text: `${title} opening` }),
    section("Must admit", { items: [`${title} concession`] }),
  ]),
});

export const caseFixture: CaseBriefingData = {
  case_id: "SYNTHETIC-1",
  snapshot_hash: "abcdef0123456789".repeat(4),
  question: "Was the kettle moved?",
  charge_sheet: asset("The missing kettle", [
    section(null, {
      rows: [
        ["FIELD", "CASE RECORD"],
        ["Defendant", "Nobody"],
        ["Question", "Was the kettle moved?"],
      ],
    }),
    section("Agreed factual record", { items: ["The kettle was <b>warm</b>."] }),
    section("Open questions", { items: ["Who saw it?"] }),
    section("Not allowed as evidence", { text: "Rumors." }),
  ]),
  profiles: [
    profile("jon_snow", "defence", "First defender"),
    profile("tyrion_lannister", "defence", "Second defender"),
    profile("daenerys_targaryen", "prosecution", "First prosecutor"),
    profile("grey_worm", "prosecution", "Second prosecutor"),
    profile("judge_a", null, "Judge one"),
    profile("judge_b", null, "Judge two"),
    profile("judge_c", null, "Judge three"),
  ],
};
