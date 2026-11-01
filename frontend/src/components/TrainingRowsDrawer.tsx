import { useEffect, useRef } from "react";
import { api } from "../api";
import { sourceTitle } from "../trainingRows";
import { CsvGrid } from "./CsvGrid";

interface Props {
  source: "base" | number;
  designId?: string; // only this design's rows (a batch)
  designName?: string;
  onClose: () => void;
}

// A training CSV in a drawer: a batch's reviewed rows (or one design's rows of it), or the base dataset. Download gives the file as stored.
export function TrainingRowsDrawer({ source, designId, designName, onClose }: Props) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); before?.focus?.(); };
  }, [onClose]);

  const title = designId ? `${designName || designId} · ${sourceTitle(source)}` : sourceTitle(source);
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer wide" role="dialog" aria-modal="true" aria-labelledby="csv-title">
        <div className="drawer-head">
          <div>
            <span className="lbl">{source === "base" ? "Training CSV · read-only" : "Training CSV"}</span>
            <h2 id="csv-title">{title}</h2>
            <span className="mono">{source === "base" ? "ml/data/dataset_clean_v3.csv" : `ml/data/batch_files/batch_${source}.csv`}</span>
          </div>
          <div>
            <a className="btn btn-sm" href={api.trainingCsvUrl(source)} download>Download CSV</a>
            <button className="btn btn-sm btn-ghost" ref={closeRef} onClick={onClose} aria-label="Close">Close</button>
          </div>
        </div>
        <div className="drawer-body csv-body">
          <CsvGrid source={source}
            load={q => (designId ? api.designTrainingRows(designId, q) : api.trainingRows(source, q)).then(({ data }) => data)} />
        </div>
      </aside>
    </>
  );
}
