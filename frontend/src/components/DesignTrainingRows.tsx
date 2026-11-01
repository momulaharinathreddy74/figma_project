import { useState } from "react";
import { api } from "../api";
import type { ReviewState } from "../types";
import { CsvGrid } from "./CsvGrid";

interface Props {
  id: string;
  batch: NonNullable<ReviewState["batch"]>;
  reloadKey: unknown;
}

// "Training rows of this design": its rows from the batch file, next to the label review. Shown once the design is in a batch.
export function DesignTrainingRows({ id, batch, reloadKey }: Props) {
  const [open, setOpen] = useState(false);
  return (
    <section className="labels" aria-label="Training rows of this design">
      <div className="raw-bar">
        <button className="btn btn-sm btn-ghost" aria-expanded={open} aria-controls="design-rows" onClick={() => setOpen(o => !o)}>
          <span className="caret" aria-hidden="true">{open ? "−" : "+"}</span>Training rows of this design (batch {batch.id}, {batch.n_rows} rows)
        </button>
        {open && <div><a className="btn btn-sm" href={api.trainingCsvUrl(batch.id)} download>Download batch CSV</a></div>}
      </div>
      {open && (
        <div id="design-rows" className="lr-body">
          <p className="sub">These rows are stored for training in the batch’s own file. The base dataset is never changed.</p>
          <CsvGrid source={batch.id} reloadKey={reloadKey} load={q => api.designTrainingRows(id, q).then(({ data }) => data)} />
        </div>
      )}
    </section>
  );
}
