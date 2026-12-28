import type { Section } from "./case";

type SectionContentProps = {
  section: Section;
  /** Numbers are added for reference only. "questions" lets the category of each item stand out. */
  list?: "plain" | "numbered" | "questions";
};

/** Renders a section's text, list and table exactly as supplied, always as plain text. */
export function SectionContent({ section, list = "plain" }: SectionContentProps) {
  const [header, ...rows] = section.rows;
  const List = list === "numbered" ? "ol" : "ul";
  return (
    <>
      {section.text && <p>{section.text}</p>}
      {section.items.length > 0 && (
        <List className={`case-list case-list-${list}`}>
          {section.items.map((item) => (
            <li key={item}>{list === "questions" ? <Question text={item} /> : item}</li>
          ))}
        </List>
      )}
      {header && (
        <table>
          <thead>
            <tr>
              {header.map((cell) => (
                <th key={cell} scope="col">
                  {cell}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row[0]}>
                {row.map((cell, column) => (
                  <td key={column}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}

/** Sets off a leading category such as "Urgency:". The wording stays as it is. */
function Question({ text }: { text: string }) {
  const category = /^[^\s:?]+:/.exec(text)?.[0];
  if (!category) return text;
  return (
    <>
      <strong>{category}</strong>
      {text.slice(category.length)}
    </>
  );
}
