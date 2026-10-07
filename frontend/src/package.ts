// What the Designs tab and the workspace send to POST /package/plan and /package/zip. The backend decides the
// defaults, the validation and the duplicate check; this only sends what was typed.
import type { PackageBody, PackageEntryBody, PackageParams } from "./api";
import type { PlanEntry } from "./types";

export interface Shared { subject_area: string; topic: string }

// Values typed for one design. Empty means "use the default"; `edit` shows the design's own subject area and topic.
export interface PkValues { slide_name: string; slide_id: string; subject_area: string; topic: string; edit: boolean }
export const emptyPk = (): PkValues => ({ slide_name: "", slide_id: "", subject_area: "", topic: "", edit: false });

// Same key as the old dashboard, so the last values carry over.
export const SHARED_KEY = "figma2code.shared-path";

export function loadShared(): Shared {
  try {
    const v = JSON.parse(localStorage.getItem(SHARED_KEY) || "{}") as Partial<Shared> | null;
    return { subject_area: String(v?.subject_area ?? ""), topic: String(v?.topic ?? "") };
  } catch {
    return { subject_area: "", topic: "" }; // storage blocked or unreadable: start empty
  }
}

export function saveShared(s: Shared): void {
  try { localStorage.setItem(SHARED_KEY, JSON.stringify(s)); } catch { /* storage blocked: nothing is remembered */ }
}

const typed = (v: string | undefined): string | undefined => {
  const t = (v ?? "").trim();
  return t || undefined;
};
// A body with only the fields that have a value: an empty field is left out, not sent as "" or null.
const compact = <T extends object>(o: T): T => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined)) as T;
const sharedBody = (s: Shared) => compact({ subject_area: typed(s.subject_area), topic: typed(s.topic) });

// design_id is a string in the backend's schema and the app's ids are strings already; String() keeps it that way
// even if a number ever gets through, so the request is valid whatever the table's id type is.
export function planBody(ids: string[], names: Record<string, string | null>, pk: Record<string, PkValues>, shared: Shared): PackageBody {
  return {
    entries: ids.map(id => {
      const p = pk[id] ?? emptyPk();
      return compact({ design_id: String(id), name: names[id] ?? undefined, slide_name: typed(p.slide_name), slide_id: typed(p.slide_id),
                       subject_area: typed(p.subject_area), topic: typed(p.topic) });
    }),
    shared: sharedBody(shared),
  };
}

// The zip request: slide id and slide name as the plan resolved them (so ids stay unique), the design's own subject
// area and topic only (the backend falls back to `shared`), and the error text for a design that failed.
export function zipBody(
  ids: string[], plan: Record<string, PlanEntry>, pk: Record<string, PkValues>, shared: Shared, failed: Record<string, string>,
): PackageBody {
  const entries: PackageEntryBody[] = ids.map(id => {
    if (failed[id]) return { design_id: String(id), error: failed[id] };
    const e = plan[id];
    const p = pk[id] ?? emptyPk();
    return compact({ design_id: String(id), slide_id: e?.slide_id, slide_name: e?.slide_name, subject_area: typed(p.subject_area), topic: typed(p.topic) });
  });
  return { entries, shared: sharedBody(shared), include_chrome: false };
}

export const planProblems = (e: PlanEntry): string[] => [...e.errors, ...e.duplicates];

// The values a generate request carries for a planned design.
export function planParams(e: PlanEntry): PackageParams {
  return { slide_id: e.slide_id, subject_area: e.subject_area, topic: e.topic, slide_name: e.slide_name };
}
