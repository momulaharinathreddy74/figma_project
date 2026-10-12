import { useCallback, useRef, useState } from "react";
import { api, ApiError, type PackageParams } from "../api";
import { nameList, saveBlob } from "../format";
import type { OpName } from "../ops";
import { planParams, zipBody, type PkValues, type Shared } from "../package";
import type { PlanState } from "./usePlan";

export type BulkOp = OpName | "zip";

export interface BulkState {
  status: "idle" | "running" | "done" | "stopped";
  op: BulkOp | null;
  ids: string[];
  done: number;
  failed: number;
  phase: "preparing" | "zipping" | null;
}

export interface BulkMsg {
  kind: "info" | "ok" | "warn" | "error";
  text: string;
  retry: boolean;
}

export const IDLE_BULK: BulkState = { status: "idle", op: null, ids: [], done: 0, failed: 0, phase: null };

// What the bulk runs need from the app. Read when a run starts and again as it goes, so they may change meanwhile.
export interface BulkDeps {
  ids: () => string[]; // the ticked designs, in list order
  nameOf: (id: string) => string;
  hasResult: (id: string) => boolean; // generated successfully before
  exec: (id: string, op: OpName, pkg?: PackageParams, bulk?: boolean) => Promise<{ ok: boolean; error?: string }>;
  markQueued: (ids: string[], op: OpName) => void;
  clearQueued: (ids: string[]) => void;
  flushPlan: () => Promise<PlanState>;
  pk: () => Record<string, PkValues>;
  shared: () => Shared;
}

// Normalize / Classify / Generate / Download zip for the ticked designs, one design at a time. A failure marks that
// design and the run carries on; Stop ends it after the current design.
export function useBulk(deps: BulkDeps) {
  const [bulk, setBulk] = useState<BulkState>(IDLE_BULK);
  const [msg, setMsg] = useState<BulkMsg | null>(null);
  const d = useRef(deps);
  d.current = deps;
  const stopFlag = useRef(false);
  const running = useRef(false);

  const count = (patch: (b: BulkState) => BulkState) => setBulk(patch);
  const names = (ids: string[]) => nameList(ids.map(id => d.current.nameOf(id)));

  const runOps = async (op: OpName, ids: string[]) => {
    const dep = d.current;
    const plan = op === "generate" ? await dep.flushPlan() : null;
    setBulk({ status: "running", op, ids, done: 0, failed: 0, phase: null });
    dep.markQueued(ids, op);
    for (const id of ids) {
      if (stopFlag.current) break;
      const e = plan?.entries[id];
      const r = await dep.exec(id, op, e ? planParams(e) : undefined, true);
      count(b => ({ ...b, done: b.done + 1, failed: b.failed + (r.ok ? 0 : 1) }));
    }
    dep.clearQueued(ids);
    setBulk(b => ({ ...b, status: stopFlag.current ? "stopped" : "done" }));
  };

  const runZip = async (ids: string[]) => {
    const dep = d.current;
    const plan = await dep.flushPlan();
    if (plan.status === "error") {
      setMsg({ kind: "error", retry: true, text: `Couldn’t check the paths, so no zip was built. ${plan.error}` });
      return;
    }
    // designs generated before are used as they are; the others are generated now, one at a time
    const ready = ids.filter(id => dep.hasResult(id));
    const todo = ids.filter(id => !ready.includes(id));
    const failed: Record<string, string> = {};
    setBulk({ status: "running", op: "zip", ids, done: ready.length, failed: 0, phase: "preparing" });
    dep.markQueued(todo, "generate");
    for (const id of todo) {
      if (stopFlag.current) break;
      const e = plan.entries[id];
      const r = await dep.exec(id, "generate", e ? planParams(e) : undefined, true);
      if (r.ok) ready.push(id);
      else failed[id] = r.error ?? "Generate failed.";
      count(b => ({ ...b, done: b.done + 1, failed: b.failed + (r.ok ? 0 : 1) }));
    }
    dep.clearQueued(todo);
    const failedIds = ids.filter(id => failed[id]);
    if (stopFlag.current) {
      setBulk(b => ({ ...b, status: "stopped", phase: null }));
      setMsg({ kind: "info", retry: false, text: `Stopped. ${ready.length} of ${ids.length} ready. Nothing was downloaded.` });
      return;
    }
    if (!ready.length) {
      setBulk(b => ({ ...b, status: "done", phase: null }));
      setMsg({ kind: "error", retry: true, text: `Nothing downloaded. ${failedIds.length} failed: ${names(failedIds)}.` });
      return;
    }
    setBulk(b => ({ ...b, phase: "zipping" }));
    try {
      const { blob, filename } = await api.packageZip(zipBody(ids, plan.entries, dep.pk(), dep.shared(), failed));
      saveBlob(blob, filename);
      setMsg(failedIds.length
        ? { kind: "warn", retry: false, text: `Downloaded ${filename} with ${ready.length} of ${ids.length} designs. ${failedIds.length} failed and are listed in summary.json: ${names(failedIds)}.` }
        : { kind: "ok", retry: false, text: `Downloaded ${filename} with ${ready.length} designs.` });
    } catch (e) {
      const refused = e instanceof ApiError && e.status === 422;
      const text = e instanceof Error ? e.message : String(e);
      setMsg(refused
        ? { kind: "error", retry: false, text: `The zip was refused. ${text.replace(/[.\s]*$/, ".")} Fix the designs marked in the Package list, then download again.` }
        : { kind: "error", retry: true, text: `Couldn’t build the zip. ${text}` });
    }
    setBulk(b => ({ ...b, status: "done", phase: null }));
  };

  const run = useCallback(async (op: BulkOp) => {
    const ids = d.current.ids();
    if (!ids.length || running.current) return;
    running.current = true;
    stopFlag.current = false;
    setMsg(null);
    try {
      if (op === "zip") await runZip(ids);
      else await runOps(op, ids);
    } finally {
      running.current = false;
    }
  }, []);

  return { bulk, msg, setMsg, run, stop: () => { stopFlag.current = true; }, reset: () => { setBulk(IDLE_BULK); setMsg(null); } };
}
