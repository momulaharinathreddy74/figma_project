// The mark: a 3 x 3 grid of tiles with one tile in the accent colour (the same drawing as public/favicon.svg).
const CELLS = [0, 1, 2].flatMap(r => [0, 1, 2].map(c => ({ r, c })));

export function LogoMark({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      {CELLS.map(({ r, c }) => (
        <rect key={`${r}${c}`} x={c * 8} y={r * 8} width="7" height="7" rx="1.6" fill={r === 0 && c === 2 ? "var(--accent)" : "var(--ink)"} />
      ))}
    </svg>
  );
}

export function Logo() {
  return (
    <span className="logo">
      <LogoMark />
      <span className="wordmark">Vista</span>
      <span className="poc-tag">POC</span>
    </span>
  );
}
