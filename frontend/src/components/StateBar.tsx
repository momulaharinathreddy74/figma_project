import { STATE_LABEL, STATE_ORDER, STATE_TONE, type DesignState } from "../designState";
import { plural } from "../format";

interface Props {
  counts: Record<DesignState, number>;
  filter: DesignState | null;
  onToggle: (s: DesignState) => void;
}

// Where all designs stand, as one bar split by state, with a legend of counts under it. Clicking a segment or a legend
// item filters the list to that state; clicking it again clears the filter.
export function StateBar({ counts, filter, onToggle }: Props) {
  const total = STATE_ORDER.reduce((n, s) => n + counts[s], 0);
  if (total === 0) return null;
  const tip = (s: DesignState) => `${STATE_LABEL[s]}: ${plural(counts[s], "design", "designs")}. ${filter === s ? "Click to show all." : "Click to filter."}`;
  return (
    <div className="statebar">
      <div className="sb-track" aria-hidden="true">
        {STATE_ORDER.filter(s => counts[s] > 0).map(s => (
          <button key={s} type="button" className={`sb-seg ${STATE_TONE[s]}${filter && filter !== s ? " dim" : ""}`}
            style={{ flexGrow: counts[s] }} tabIndex={-1} aria-hidden="true" title={tip(s)} onClick={() => onToggle(s)} />
        ))}
      </div>
      <div className="sb-legend">
        {STATE_ORDER.map(s => (
          <button key={s} type="button" className={`sb-item${filter === s ? " on" : ""}`} aria-pressed={filter === s}
            disabled={counts[s] === 0 && filter !== s} title={tip(s)} onClick={() => onToggle(s)}>
            <span className={`sb-dot ${STATE_TONE[s]}`} aria-hidden="true" />
            <span>{STATE_LABEL[s]}</span>
            <span className="sb-n">{counts[s]}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
