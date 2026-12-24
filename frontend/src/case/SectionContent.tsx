import type { Section } from "./case";

/** Renders a section's text, list and table exactly as supplied, always as plain text. */
export function SectionContent({ section }: { section: Section }) {
  const [header, ...rows] = section.rows;
  return (
    <>
      {section.text && <p>{section.text}</p>}
      {section.items.length > 0 && (
        <ul>
          {section.items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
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
