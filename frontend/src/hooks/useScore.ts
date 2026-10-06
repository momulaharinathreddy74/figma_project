import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { DesignRow } from "../types";

export interface ScoreRow {
  id: string;
  name: string;
  widgets: number;
  tiles: number;
  attention: number; // items that need attention (flags.counts.attention_items)
  info: number;
  errors: number; // validation errors
  ms: number;
}

export interface ScoreState {
  status: "idle" | "running" | "done" | "stopped" | "error";
  rows: ScoreRow[];
  index: number; // the design being scored (or the one that failed)
  elapsed: number;
  total: number;
  error: string;
}

export const IDLE_SCORE: ScoreState = { status: "idle", rows: [], index: 0, elapsed: 0, total: 0, error: "" };

// Score all: generate every design of the list one at a time and keep only the counts. It changes nothing in the
// generator: the same POST /designs/{id}/generate a person would run. A failure stops the run; `run(index)` retries from it.
export function useScore(designs: DesignRow[]) {
  const [score, setScore] = useState<ScoreState>(IDLE_SCORE);
  const scoreRef = useRef(score);
  scoreRef.current = score;
  const designsRef = useRef(designs);
  designsRef.current = designs;
  const stopFlag = useRef(false);
  const timer = useRef<ReturnType<typeof setInterval> | undefined>(undefined);
  useEffect(() => () => { clearInterval(timer.current); stopFlag.current = true; }, []);

  const run = useCallback(async (from = 0) => {
    const list = designsRef.current;
    if (!list.length || scoreRef.current.status === "running") return;
    stopFlag.current = false;
    const prev = from ? scoreRef.current : null;
    const t0 = Date.now() - (prev ? prev.elapsed : 0);
    setScore({ status: "running", rows: prev ? prev.rows : [], index: from, elapsed: prev ? prev.elapsed : 0, total: list.length, error: "" });
    clearInterval(timer.current);
    timer.current = setInterval(() => setScore(s => ({ ...s, elapsed: Date.now() - t0 })), 200);
    const end = (status: ScoreState["status"], extra: Partial<ScoreState> = {}) => {
      clearInterval(timer.current);
      setScore(s => ({ ...s, status, elapsed: Date.now() - t0, ...extra }));
    };
    for (let i = from; i < list.length; i++) {
      if (stopFlag.current) return end("stopped");
      setScore(s => ({ ...s, index: i }));
      const d = list[i];
      try {
        const { data, ms } = await api.generate(d.id, { reclassify: false, includeChrome: false });
        const row: ScoreRow = {
          id: d.id, name: d.name || "Untitled", widgets: data.page.widgets.length, tiles: data.page.tiles.length,
          attention: data.flags.counts.attention_items, info: data.flags.counts.info_items,
          errors: data.report.validation_errors.length, ms,
        };
        setScore(s => ({ ...s, rows: [...s.rows, row] }));
      } catch (e) {
        return end("error", { index: i, error: `Stopped at “${d.name || "Untitled"}”: ${e instanceof Error ? e.message : String(e)}` });
      }
    }
    end("done");
  }, []);

  return { score, run, stop: () => { stopFlag.current = true; } };
}
