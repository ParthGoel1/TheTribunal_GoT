const archCenters = [136, 400, 664];

/** Decorative: three identical seats, because no judge outranks another. */
export function ChamberArches() {
  return (
    <svg className="arches" viewBox="0 0 800 376" aria-hidden="true">
      {archCenters.map((x) => (
        <g key={x} transform={`translate(${x} 0)`}>
          <path d="M-112 330V152C-112 72-52 30 0 8C52 30 112 72 112 152V330Z" fill="#6b3348" />
          <path d="M-94 330V156C-94 86-43 49 0 31C43 49 94 86 94 156V330Z" fill="#260c17" />
          <path d="M0 8C52 30 112 72 112 152V330H94V156C94 86 43 49 0 31Z" fill="#92566c" />
          <path d="M-36 330V176Q-34 162 0 148Q34 162 36 176V330Z" fill="#7a3e54" />
          <path d="M0 148Q34 162 36 176V330H0Z" fill="#5a2539" />
          <path d="M-50 256H50V270H-50Z" fill="#a9748a" />
          <path d="M-46 270H46V330H-46Z" fill="#451a2b" />
        </g>
      ))}
      <path d="M0 330H800V346H0Z" fill="#a9748a" />
      <path d="M0 346H800V376H0Z" fill="#5a2539" />
    </svg>
  );
}

/** The same three seats as a small mark for the page header. */
export function ArchesMark() {
  return (
    <svg className="arches-mark" viewBox="0 0 66 26" aria-hidden="true">
      {[11, 33, 55].map((x) => (
        <path key={x} transform={`translate(${x} 0)`} d="M-8 24V12C-8 6-4 3 0 1C4 3 8 6 8 12V24Z" />
      ))}
      <path d="M0 24H66V26H0Z" />
    </svg>
  );
}
