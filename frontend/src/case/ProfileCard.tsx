import type { Asset } from "./case";
import { SectionContent } from "./SectionContent";

type ProfileCardProps = { profile: Asset; level: 3 | 4 };

/** One structure for every advocate and judge, so none is given more weight. */
export function ProfileCard({ profile, level }: ProfileCardProps) {
  const Title = `h${level}` as const;
  const Heading = `h${level + 1}` as "h4" | "h5";
  const [opening, ...rest] = profile.sections;
  return (
    <article className="panel profile">
      <Title>{profile.title}</Title>
      {profile.subtitle && <p className="subtitle">{profile.subtitle}</p>}
      {opening && (
        <>
          <Heading>{opening.heading}</Heading>
          <SectionContent section={opening} />
        </>
      )}
      <details>
        <summary>Full profile of {profile.title}</summary>
        {rest.map((section) => (
          <div key={section.heading} className="profile-section">
            <Heading>{section.heading}</Heading>
            <SectionContent section={section} />
          </div>
        ))}
      </details>
    </article>
  );
}
