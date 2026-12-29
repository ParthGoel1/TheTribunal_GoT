import type { ReactNode } from "react";

export type ComparedRow = {
  name: string;
  /** More about the row, below its name. */
  detail?: ReactNode;
  earlier: ReactNode;
  later: ReactNode;
};

type ComparisonTableProps = {
  caption: string;
  rows: ComparedRow[];
  heads?: { earlier: ReactNode; later: ReactNode };
};

/**
 * One line for each thing that is compared, with the earlier trial always first. On phones the name
 * of a line moves above its two values. The roles keep it a table for screen readers even then.
 */
export function ComparisonTable({ caption, rows, heads }: ComparisonTableProps) {
  return (
    <table className="compared" role="table" aria-label={caption}>
      <thead role="rowgroup">
        <tr role="row">
          <th role="columnheader" scope="col">
            <span className="visually-hidden">Compared</span>
          </th>
          <th role="columnheader" scope="col">
            <strong>Earlier trial</strong>
            {heads?.earlier}
          </th>
          <th role="columnheader" scope="col">
            <strong>Later trial</strong>
            {heads?.later}
          </th>
        </tr>
      </thead>
      <tbody role="rowgroup">
        {rows.map(({ name, detail, earlier, later }) => (
          <tr role="row" key={name}>
            <th role="rowheader" scope="row">
              {name}
              {detail}
            </th>
            <td role="cell">{earlier}</td>
            <td role="cell">{later}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
