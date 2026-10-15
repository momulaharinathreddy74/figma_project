// The real design shown in section four of the story page, exported from a saved design by backend/export_showcase.py
// (python export_showcase.py <design id> ../frontend/src/landing/showcase.json). It holds the generated tiles, the
// classified source components that became them, and a drawing of the source frame; the raw design JSON is not kept.
import data from "./showcase.json";

export type Shape =
  | { t: "r"; x: number; y: number; w: number; h: number; rx?: number; f?: string; fo?: number; s?: string; sw?: number; sh?: number }
  | { t: "e"; cx: number; cy: number; rx: number; ry: number; f: string; fo?: number }
  | { t: "p"; d: string; f: string; fo?: number }
  | { t: "l"; pts: [number, number][]; s: string; sw: number; so?: number }
  | {
      t: "x"; x: number; y: number; a: "start" | "middle" | "end"; z: number; wt: number; f: string; fam: string;
      fo?: number; ls?: number; s?: string; lines?: string[]; lh?: number; w?: number;
    };

export interface ShowcaseTile {
  id: string;
  col: number; // 0-based
  row: number;
  cols: number;
  rows: number;
  type: string; // the widget type, e.g. doughnut2d
  title: string;
  label: string; // what the classifier called the source component
  confidence: number;
}

export interface ShowcaseBox {
  tile: string;
  x: number; // in frame pixels
  y: number;
  w: number;
  h: number;
  label: string;
  confidence: number;
}

export interface Shadow { dx: number; dy: number; b: number; c: string; o: number }

export interface Showcase {
  design: { name: string; w: number; h: number };
  summary: { tiles: number; widgets: number; attention: number; info: number; classifier: string };
  tiles: ShowcaseTile[];
  boxes: ShowcaseBox[];
  shadows: Shadow[];
  shapes: Shape[];
}

export const showcase = data as unknown as Showcase;
