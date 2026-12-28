import type { Mode } from "./configuration";

/** Seven seats, resting on one model or each on its own. Decorative: the text says the same. */
export function VersionPicture({ mode }: { mode: Mode }) {
  const seats = [0, 1, 2, 3, 4, 5, 6].map((index) => index * 30 + 13);
  return (
    <svg className="version-picture" viewBox="0 0 206 42" aria-hidden="true">
      {seats.map((x) => (
        <path key={x} d={`M${x - 9} 30V15C${x - 9} 8 ${x - 4} 4 ${x} 2C${x + 4} 4 ${x + 9} 8 ${x + 9} 15V30Z`} />
      ))}
      {mode === "single_model" ? (
        <rect x="2" y="34" width="202" height="6" />
      ) : (
        seats.map((x) => <rect key={x} x={x - 11} y="34" width="22" height="6" />)
      )}
    </svg>
  );
}
