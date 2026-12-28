import { Button } from "../ui/Button";
import type { Asset } from "./case";
import { SectionContent } from "./SectionContent";

type ProfileCardProps = {
  profile: Asset;
  level: 4 | 5;
  /** Opens the full profile elsewhere. Without it, the profile unfolds in place. */
  onOpen?: () => void;
};

/** One structure for every advocate and judge, so none is given more weight. */
export function ProfileCard({ profile, level, onOpen }: ProfileCardProps) {
  const Title = `h${level}` as const;
  const Heading = `h${level + 1}` as "h5" | "h6";
  const [opening, ...rest] = profile.sections;
  return (
    <article className="panel profile">
      <Title>{profile.title}</Title>
      {profile.subtitle && <p className="subtitle">{profile.subtitle}</p>}
      {opening && (
        <div className="profile-section">
          <Heading>{opening.heading}</Heading>
          <SectionContent section={opening} />
        </div>
      )}
      {onOpen ? (
        <Button kind="secondary" onClick={onOpen}>
          Full profile <span className="visually-hidden">of {profile.title}</span>
        </Button>
      ) : (
        <details>
          <summary>
            Full profile <span className="visually-hidden">of {profile.title}</span>
          </summary>
          {rest.map((section) => (
            <div key={section.heading} className="profile-section">
              <Heading>{section.heading}</Heading>
              <SectionContent section={section} />
            </div>
          ))}
        </details>
      )}
    </article>
  );
}

/** The complete profile, for reading by itself. Place it below an h2 with its title. */
export function FullProfile({ profile }: { profile: Asset }) {
  return (
    <div className="full-profile">
      {profile.subtitle && <p className="subtitle">{profile.subtitle}</p>}
      {profile.sections.map((section) => (
        <section key={section.heading} className="profile-section">
          <h3>{section.heading}</h3>
          <SectionContent section={section} />
        </section>
      ))}
    </div>
  );
}
