import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { planBody, type PkValues, type Shared } from "../package";
import type { PlanEntry } from "../types";

export interface PlanState {
  entries: Record<string, PlanEntry>;
  sharedErrors: string[];
  status: "idle" | "ok" | "error";
  error: string;
}

export const EMPTY_PLAN: PlanState = { entries: {}, sharedErrors: [], status: "idle", error: "" };

// POST /package/plan, debounced: the path, validation and duplicate warnings for the given designs. `flush` asks
// right now (before a zip) and returns the answer.
export function usePlan(ids: string[], names: Record<string, string | null>, pk: Record<string, PkValues>, shared: Shared, enabled = true) {
  const body = planBody(ids, names, pk, shared);
  const key = JSON.stringify(body);
  const latest = useRef(body);
  latest.current = body;
  const seq = useRef(0);
  const [plan, setPlan] = useState<PlanState>(EMPTY_PLAN);

  const flush = useCallback(async (): Promise<PlanState> => {
    const mine = ++seq.current;
    let next: PlanState;
    try {
      const { data } = await api.packagePlan(latest.current);
      next = { entries: Object.fromEntries(data.entries.map(e => [e.design_id, e])), sharedErrors: data.shared_errors, status: "ok", error: "" };
    } catch (e) {
      next = { ...EMPTY_PLAN, status: "error", error: e instanceof Error ? e.message : String(e) };
    }
    if (mine === seq.current) setPlan(next); // a newer request has its own answer coming
    return next;
  }, []);

  useEffect(() => {
    if (!enabled) return;
    const t = setTimeout(() => { void flush(); }, 250);
    return () => clearTimeout(t);
  }, [key, enabled, flush]);

  return { plan, flush };
}
