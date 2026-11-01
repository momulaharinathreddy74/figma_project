import { useState } from "react";
import type { Place } from "../componentPopover";
import { progressText, thoughtText } from "../tileReview";
import { CLASSES } from "../trainingRows";
import type { ReviewComponent, ReviewProgress } from "../types";
import { Spinner } from "./Spinner";

interface Props {
  title: string;
  components: ReviewComponent[]; // the flagged components this tile was built from
  progress: ReviewProgress; // of the whole design
  place: Place;
  width: number;
  saving: string | null; // the node being saved
  error: string;
  onChoose: (nodeId: string, label: string) => void;
  onClose: () => void;
}

// The review control that opens next to a tile marked Review: each flagged component with what the pipeline and Jev answered,
// and the four classes to pick from. A pick is saved at once; the design joins the open batch when its last flagged component is decided.
export function TileReview({ title, components, progress, place, width, saving, error, onChoose, onClose }: Props) {
  const [open, setOpen] = useState(true);
  const left = components.filter(c => !c.decided).length;
  return (
    <div className={`cpop rv-pop ${place.side}`} style={{ left: place.left, top: place.top, bottom: place.bottom, width }}
      role="dialog" aria-label={`Review the tile ${title}`} onClick={e => e.stopPropagation()}>
      <div className="cpop-head">
        <span className="cpop-label">review</span>
        <span className="cpop-name">{title}</span>
        <button className="btn btn-sm btn-ghost rv-close" onClick={onClose} aria-label="Close the review">Close</button>
      </div>
      <div className="cpop-quick" role="status">{progressText(progress)}</div>
      {open && components.map(c => (
        <div key={c.node_id} className={`rv-comp${c.decided ? " done" : ""}`}>
          <div className="rv-line"><span className="cpop-label">{c.label || "unlabelled"}</span><span className="cpop-name">{c.name || c.node_id}</span></div>
          <div className="cpop-quick">{thoughtText(c)}{c.note ? ` · ${c.note}` : ""}</div>
          <div className="rv-choices" role="group" aria-label={`Class of ${c.name || c.node_id}`}>
            {CLASSES.map(k => (
              <button key={k} className={`btn btn-sm${c.decision === k ? " btn-primary" : ""}`} aria-pressed={c.decision === k}
                disabled={saving !== null} onClick={() => onChoose(c.node_id, k)}>
                {saving === c.node_id && c.decision !== k ? <Spinner /> : null}{k}
              </button>
            ))}
          </div>
        </div>
      ))}
      {error && <div className="cpop-note error" role="alert"><span>{error}</span></div>}
      {left === 0 && <div className="cpop-note" role="status"><span>Every flagged component of this tile is reviewed.</span>
        <button className="btn btn-sm" onClick={() => setOpen(o => !o)}>{open ? "Hide" : "Show"}</button></div>}
    </div>
  );
}
