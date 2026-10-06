import { fmtMs } from "../format";
import type { ScoreState } from "../hooks/useScore";
import { Spinner } from "./Spinner";

interface Props {
  score: ScoreState;
  designCount: number;
  onRun: (from: number) => void;
  onStop: () => void;
  onOpen: (id: string) => void;
}

// Score only: the table is a readout of what Generate returns for each design; nothing here changes the generator.
export function ScoreScreen({ score, designCount, onRun, onStop, onOpen }: Props) {
  const running = score.status === "running";
  const done = score.rows.length;
  const total = score.total || designCount;
  const sum = (k: "widgets" | "tiles" | "attention" | "info" | "errors" | "ms") => score.rows.reduce((n, r) => n + r[k], 0);
  const progress = running ? `Scoring ${Math.min(score.index + 1, total)} of ${total}`
    : score.status === "done" ? `Finished ${done} of ${total}.` : `Stopped after ${done} of ${total}.`;
  const empty = designCount ? `No results yet. Generate all scores the ${designCount} saved designs one at a time.` : "There are no saved designs to score.";

  return (
    <div className="page">
      <div className="page-head">
        <h1>Score all</h1>
        <p className="sub" style={{ maxWidth: 640, textWrap: "pretty" }}>
          Score only: results here don’t change the generator. Designs are generated one at a time, using the cached classification when it is valid; otherwise the classifier runs.
        </p>
      </div>
      <div className="toolbar">
        <button className="btn btn-primary" disabled={running || !designCount} onClick={() => onRun(0)}>
          {running && <Spinner />}{running ? "Generating…" : done ? "Generate all again" : "Generate all"}
        </button>
        <button className="btn" disabled={!running} onClick={onStop}>Stop</button>
      </div>

      {score.status !== "idle" && (
        <div className="score-progress">
          <div role="status" aria-live="polite" className="score-line">
            <span>{progress}{running && score.rows.length < total ? ` · ${score.rows.length} done` : ""}</span>
            <span className="mono">{(score.elapsed / 1000).toFixed(1)} s</span>
          </div>
          <div role="progressbar" aria-label="Score all progress" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done} className="bar">
            <div style={{ width: `${total ? (done / total) * 100 : 0}%` }} />
          </div>
        </div>
      )}

      {score.status === "error" && (
        <div className="msg error" role="alert">
          <span>{score.error}</span>
          <button className="btn btn-sm" onClick={() => onRun(score.index)}>Retry from this design</button>
        </div>
      )}

      {done === 0 && <p className="score-empty">{empty}</p>}
      {done > 0 && (
        <div className="table score" role="table" aria-label="Score results">
          <div className="srow shead" role="row">
            <span role="columnheader">Design</span>
            <span role="columnheader" className="num">Widgets</span><span role="columnheader" className="num">Tiles</span>
            <span role="columnheader" className="num">Needs attention</span><span role="columnheader" className="num">Info</span>
            <span role="columnheader" className="num">Errors</span><span role="columnheader" className="num">Time</span>
          </div>
          {score.rows.map(r => (
            <div className="srow" role="row" key={r.id}>
              <span role="cell"><button className="name-btn" onClick={() => onOpen(r.id)}>{r.name}</button></span>
              <span role="cell" className="num">{r.widgets}</span>
              <span role="cell" className="num">{r.tiles}</span>
              <span role="cell" className={`num${r.attention ? " attn" : " dim"}`}>{r.attention}</span>
              <span role="cell" className="num dim">{r.info}</span>
              <span role="cell" className={`num${r.errors ? " err" : " dim"}`}>{r.errors}</span>
              <span role="cell" className="num mono">{fmtMs(r.ms)}</span>
            </div>
          ))}
          <div className="srow stotal" role="row">
            <span role="cell">Total · {done === 1 ? "1 design" : `${done} designs`}</span>
            <span role="cell" className="num">{sum("widgets")}</span><span role="cell" className="num">{sum("tiles")}</span>
            <span role="cell" className="num">{sum("attention")}</span><span role="cell" className="num">{sum("info")}</span>
            <span role="cell" className="num">{sum("errors")}</span><span role="cell" className="num mono">{fmtMs(sum("ms"))}</span>
          </div>
        </div>
      )}
    </div>
  );
}
