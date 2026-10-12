import { useCallback, useState } from "react";
import { api } from "../api";
import type { DeepHealth } from "../types";

export interface Conn {
  status: "idle" | "running" | "ok" | "error"; // ok = the service answered; `deep` says what it could reach
  ms: number | null;
  at: Date | null;
  msg: string;
  deep: DeepHealth | null;
}

export const IDLE_CONN: Conn = { status: "idle", ms: null, at: null, msg: "", deep: null };

export function connLabel(c: Conn): string {
  if (c.status === "idle") return "Not checked";
  if (c.status === "running") return "Checking…";
  if (c.status === "error") return "Backend unreachable";
  return c.deep?.supabase === "error" ? "Database error" : "Connected";
}

// "ok" (green), "error" (red) or "" (neutral) for the dot.
export function connDot(c: Conn): "ok" | "error" | "" {
  if (c.status === "ok") return c.deep?.supabase === "error" ? "error" : "ok";
  return c.status === "error" ? "error" : "";
}

// GET /health?deep=true: the service answers, and whether Supabase works, the classifier key is set, and its version.
export function useConn() {
  const [conn, setConn] = useState<Conn>(IDLE_CONN);
  const test = useCallback(async () => {
    setConn(c => ({ ...c, status: "running" }));
    try {
      const { data, ms } = await api.healthDeep();
      setConn({ status: "ok", ms, at: new Date(), msg: "", deep: "supabase" in data ? data : null });
    } catch (e) {
      setConn({ status: "error", ms: null, at: new Date(), msg: e instanceof Error ? e.message : String(e), deep: null });
    }
  }, []);
  return { conn, test };
}
