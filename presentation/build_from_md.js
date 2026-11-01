// Builds a .pptx from ../presentation.md (Marp-style markdown): one slide per "---" section.
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");
const { applyTheme } = require("/Users/m.harinathreddy/Library/Application Support/Claude/local-agent-mode-sessions/skills-plugin/4fbfceee-75ce-49d8-b1a0-0ddc3836fe3c/5d7f620e-3b58-46e7-ba6c-3facebd943e1/skills/pptx/scripts/apply_theme.js");

const THEME = {
  name: "figma2code", headFontFace: "Cambria", bodyFontFace: "Calibri",
  colors: { dk1: "0F1B2D", lt1: "FFFFFF", dk2: "1F3A5F", lt2: "EEF2F6", accent1: "0E9AA7", accent2: "F5A524",
            accent3: "5B6B82", accent4: "E4572E", accent5: "7A5CFA", accent6: "2E9E6B", hlink: "0E9AA7", folHlink: "5B6B82" },
};
const HEAD = THEME.headFontFace, BODY = THEME.bodyFontFace, MONO = "Courier New";

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9"; // 10 x 5.625
pres.theme = { headFontFace: HEAD, bodyFontFace: BODY };
pres.title = "figma2code: technical presentation";
const C = pres.SchemeColor;
const X0 = 0.5, W = 9.0, Y0 = 1.1, YMAX = 5.25;

pres.defineSlideMaster({ title: "TITLE_DARK", background: { color: C.text1 }, objects: [] });
pres.defineSlideMaster({
  title: "CONTENT", background: { color: C.background2 },
  slideNumber: { x: 9.1, y: 5.28, w: 0.5, h: 0.25, fontFace: BODY, fontSize: 10, color: C.accent3 },
  objects: [],
});

// ---------- parsing ----------
let md = fs.readFileSync(path.join(__dirname, "..", "presentation.md"), "utf8");
md = md.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, "");
const sections = md.split(/\r?\n---\r?\n/).map(s => s.trim()).filter(Boolean);

function parseSlide(src) {
  const lines = src.split(/\r?\n/);
  const out = { title: "", blocks: [], notes: "" };
  let i = 0, mermaidIndex = out.mermaidStart || 0;
  const flushPara = [];
  while (i < lines.length) {
    const ln = lines[i];
    if (ln.trim().startsWith("<!--")) {
      let buf = [];
      while (i < lines.length) { buf.push(lines[i]); if (lines[i].includes("-->")) break; i++; }
      out.notes = buf.join("\n").replace(/<!--/, "").replace(/-->/, "").replace(/^\s*Notes:\s*/i, "").trim().replace(/\s*\n\s*/g, " ");
      i++; continue;
    }
    if (ln.startsWith("```")) {
      const lang = ln.slice(3).trim(); const buf = []; i++;
      while (i < lines.length && !lines[i].startsWith("```")) { buf.push(lines[i]); i++; }
      i++;
      out.blocks.push(lang === "mermaid" ? { t: "mermaid" } : { t: "code", lang, lines: buf });
      continue;
    }
    if (/^# /.test(ln)) { out.title = ln.slice(2).trim(); i++; continue; }
    if (/^## /.test(ln)) { out.blocks.push({ t: "sub", text: ln.slice(3).trim() }); i++; continue; }
    if (/^### /.test(ln)) { out.blocks.push({ t: "tag", text: ln.slice(4).trim() }); i++; continue; }
    if (ln.trim().startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        const cells = lines[i].trim().replace(/^\||\|$/g, "").split(/(?<!\\)\|/).map(c => c.trim().replace(/\\\|/g, "|"));
        if (!cells.every(c => /^:?-{2,}:?$/.test(c))) rows.push(cells);
        i++;
      }
      out.blocks.push({ t: "table", rows }); continue;
    }
    if (/^\s*([-*]|\d+\.) /.test(ln)) {
      const items = [];
      while (i < lines.length && /^\s*([-*]|\d+\.) /.test(lines[i])) {
        const m = lines[i].match(/^(\s*)([-*]|\d+\.) (.*)$/);
        items.push({ level: m[1].length >= 2 ? 1 : 0, text: m[3], num: /\d+\./.test(m[2]) });
        i++;
      }
      out.blocks.push({ t: "list", items }); continue;
    }
    if (ln.trim() === "") { i++; continue; }
    const para = [];
    while (i < lines.length && lines[i].trim() !== "" && !/^(#|```|\||\s*([-*]|\d+\.) |<!--)/.test(lines[i])) { para.push(lines[i].trim()); i++; }
    out.blocks.push({ t: "para", text: para.join(" ") });
  }
  return out;
}

function clean(s) {
  return s.replace(/&nbsp;/g, " ").replace(/<br\/?>/g, " ").replace(/\\\|/g, "|").replace(/\s+/g, " ").trim();
}
function runs(text, o = {}) {
  text = clean(text);
  const parts = text.split(/(\*\*(?:[^*]|\*(?!\*))+\*\*|`[^`]+`|\*[^*\s][^*]*\*)/).filter(p => p !== "");
  return parts.map(p => {
    if (p.startsWith("**")) return { text: p.slice(2, -2).replace(/`/g, ""), options: { ...o, bold: true } };
    if (p.startsWith("`")) return { text: p.slice(1, -1), options: { ...o, fontFace: MONO } };
    if (p.startsWith("*") && p.endsWith("*") && p.length > 2) return { text: p.slice(1, -1), options: { ...o, italic: true } };
    return { text: p, options: { ...o } };
  });
}
const plain = s => clean(s).replace(/\*\*|`/g, "").replace(/(^|\s)\*|\*(\s|$)/g, "$1$2");
const weight = s => { const t = clean(s); const code = (t.match(/`[^`]+`/g) || []).reduce((n, c) => n + c.length - 2, 0); return plain(t).length + code * 0.3; };

// ---------- height estimates ----------
const CW = 0.46; // average char width as a share of font size (Calibri)
const lines = (len, wIn, fs) => Math.max(1, Math.ceil(len * fs * CW / 72 / wIn));
const hList = (b, fs, w) => b.items.reduce((h, it) => h + lines(weight(it.text) + 2, w - 0.35 - it.level * 0.3, it.level ? fs - 1 : fs) * fs * 1.2 / 72 + fs * 0.35 / 72, 0);
function tableCols(rows, w) {
  const n = rows[0].length;
  const wt = Array.from({ length: n }, (_, c) => Math.max(...rows.map(r => Math.min(plain(r[c] || "").length, 60))) + 6);
  const tot = wt.reduce((a, b) => a + b, 0);
  return wt.map(x => (x / tot) * w);
}
function hTable(b, fs, w) {
  const cols = tableCols(b.rows, w);
  return b.rows.reduce((h, r) => h + Math.max(...r.map((c, k) => lines(weight(c), cols[k] - 0.16, fs))) * fs * 1.2 / 72 + 0.09, 0);
}
function codeFs(b, w, base) {
  const maxlen = Math.max(...b.lines.map(l => l.length), 10);
  return Math.min(base, (w - 0.3) * 72 / (0.6 * maxlen));
}
const hCode = (b, fs) => b.lines.length * fs * 1.25 / 72 + 0.22;

// ---------- diagrams ----------
function box(s, label, x, y, w, h, fill, fs = 11, sub) {
  s.addShape(pres.ShapeType.roundRect, { x, y, w, h, rectRadius: 0.06, fill: { color: fill }, line: { color: fill, width: 0 } });
  const t = sub ? [{ text: label, options: { bold: true, fontSize: fs, breakLine: true } }, { text: sub, options: { fontSize: fs - 2 } }] : label;
  s.addText(t, { x, y, w, h, align: "center", valign: "middle", fontFace: BODY, fontSize: fs, bold: !sub, color: C.background1, margin: 0.04, isTextBox: true });
}
function arrow(s, x1, y1, x2, y2, dash) {
  s.addShape(pres.ShapeType.line, { x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1), h: Math.abs(y2 - y1),
    flipH: x2 < x1, flipV: y2 < y1, line: { color: C.text1, width: 1.25, endArrowType: "triangle", dashType: dash ? "dash" : "solid" } });
}
function snake(s, items, x, y, w, perRow, fills) {
  const gap = 0.4, bw = (w - gap * (perRow - 1)) / perRow, bh = 0.95, rowGap = 0.55;
  const pos = items.map((it, i) => {
    const row = Math.floor(i / perRow), k = i % perRow;
    const col = row % 2 === 0 ? k : perRow - 1 - k;
    return { x: x + col * (bw + gap), y: y + row * (bh + rowGap) };
  });
  items.forEach((it, i) => {
    box(s, it[0], pos[i].x, pos[i].y, bw, bh, fills[i % fills.length], 12, it[1]);
    if (i > 0) {
      const a = pos[i - 1], b = pos[i];
      if (a.y === b.y) { const right = b.x > a.x; arrow(s, right ? a.x + bw : a.x, a.y + bh / 2, right ? b.x : b.x + bw, b.y + bh / 2); }
      else arrow(s, a.x + bw / 2, a.y + bh, b.x + bw / 2, b.y);
    }
  });
  return y + Math.ceil(items.length / perRow) * (bh + rowGap) - rowGap;
}
const DIAGRAMS = [
  // 0: architecture
  (s, x, y, w, h) => {
    box(s, "Figma plugin", x, y + 0.2, 1.5, 0.6, C.accent3, 11, "code.ts + ui.html");
    box(s, "Figma REST API", x, y + 1.0, 1.5, 0.6, C.accent3, 11, "FIGMA_TOKEN");
    box(s, "Supabase", x + 1.9, y + 0.2, 1.3, 0.6, C.accent2, 12, "designs_new");
    s.addShape(pres.ShapeType.roundRect, { x: x + 3.6, y, w: 3.4, h: h, rectRadius: 0.06, fill: { color: "FFFFFF" }, line: { color: C.accent1, width: 1.5 } });
    s.addText("FastAPI backend (main.py)", { x: x + 3.6, y: y + 0.03, w: 3.4, h: 0.28, align: "center", fontFace: BODY, fontSize: 11, bold: true, color: C.accent1, margin: 0, isTextBox: true });
    const mods = ["figma_rest/  link → plugin JSON", "normalizer.py + regroup.py", "classifier.py  (Jev)", "ml/  extractor + RandomForest",
                  "generator/  grid, widgets, validate", "component_info.py  hover facts + AI", "feedback/  review queue + retrain"];
    const mh = (h - 0.4) / mods.length;
    mods.forEach((m, i) => box(s, m, x + 3.75, y + 0.36 + i * mh, 3.1, mh - 0.06, i === 2 ? C.accent4 : C.accent1, 10));
    box(s, "page.json + review report", x + 7.4, y + 0.9, 1.6, 0.75, C.accent6, 11);
    box(s, "React /app\nlegacy /legacy", x + 7.4, y + 2.0, 1.6, 0.75, C.text2, 11);
    arrow(s, x + 1.5, y + 0.5, x + 1.9, y + 0.5);
    arrow(s, x + 1.5, y + 1.3, x + 3.6, y + 1.3);
    arrow(s, x + 3.2, y + 0.5, x + 3.6, y + 0.9);
    arrow(s, x + 7.0, y + 1.28, x + 7.4, y + 1.28);
    arrow(s, x + 8.2, y + 1.65, x + 8.2, y + 2.0);
  },
  // 1: pipeline
  (s, x, y, w) => snake(s, [["1. Ingest", "plugin / link / paste"], ["Supabase", "raw_json"], ["2. Normalize", "regroup + bucket"], ["3. Classify", "Jev top-down walk"],
    ["Relabel (if model)", "RandomForest, else keep Jev"], ["4. Orchestrate", "cache, errors, run summary"], ["5. Generate", "grid + widgets + validate"], ["Output", "page.json + report"]],
    x, y, w, 4, [C.accent3, C.accent2, C.accent1, C.accent4, C.accent5, C.accent1, C.accent1, C.accent6]),
  // 3: routing
  (s, x, y, w, h) => {
    box(s, "POST /classify\nor /generate", x, y + h / 2 - 0.4, 2.0, 0.8, C.accent3, 11);
    box(s, "_backend(name)", x + 2.5, y + h / 2 - 0.35, 1.7, 0.7, C.accent2, 12);
    arrow(s, x + 2.0, y + h / 2, x + 2.5, y + h / 2);
    const outs = [["auto (default)", "jev_ml if a model file exists, else jev"], ["jev", "Jev finds components and labels them"], ["jev_ml", "Jev finds components, model labels them"],
                  ["ml", "extractor finds components, model labels them"], ["labels", "extractor + stored label CSV"]];
    const oh = (h - 0.1) / outs.length - 0.08;
    outs.forEach((o, i) => {
      const oy = y + i * (oh + 0.08);
      box(s, o[0], x + 4.9, oy, 1.5, oh, i === 0 ? C.accent1 : C.accent4, 11);
      s.addText(o[1], { x: x + 6.5, y: oy, w: 2.5, h: oh, valign: "middle", fontFace: BODY, fontSize: 11, color: C.text1, margin: 0, isTextBox: true });
      arrow(s, x + 4.2, y + h / 2, x + 4.9, oy + oh / 2);
    });
  },
  // 4: sequence
  (s, x, y, w, h) => {
    const names = ["React / client", "main.py", "classify_cache", "Jev (TypeSafe AI)", "ml/pipeline", "generator/service"];
    const cw = w / names.length;
    const cx = i => x + cw * i + cw / 2;
    names.forEach((n, i) => {
      box(s, n, cx(i) - cw / 2 + 0.06, y, cw - 0.12, 0.38, i === 0 ? C.accent3 : C.accent1, 10);
      s.addShape(pres.ShapeType.line, { x: cx(i), y: y + 0.38, w: 0, h: h - 0.38, line: { color: "9AA7B8", width: 0.75, dashType: "dash" } });
    });
    const msgs = [[0, 1, "POST /designs/{id}/generate"], [1, 1, "validate_target, fetch row (Supabase)"], [1, 2, "load(id, hash, version, defs)"],
      [1, 3, "classify_design (cache miss; 2 tries/node)"], [1, 4, "relabel_jev_result (if model)"], [1, 5, "generate(raw, result)"], [5, 1, "page, report, layout, flags"],
      [1, 1, "run_summary.store"], [1, 0, "JSON + classifier status"]];
    const rh = (h - 0.5) / msgs.length;
    msgs.forEach(([a, b, t], i) => {
      const my = y + 0.38 + 0.2 + i * rh + rh / 2;
      if (a === b) {
        s.addText(t, { x: cx(a) + 0.08, y: my - rh / 2, w: 3.2, h: rh, valign: "middle", fontFace: BODY, fontSize: 10, italic: true, color: C.text1, margin: 0, isTextBox: true });
      } else {
        arrow(s, cx(a), my + 0.05, cx(b), my + 0.05, b < a);
        const lx = Math.min(cx(a), cx(b)) + 0.05;
        s.addText(t, { x: lx, y: my - rh / 2 - 0.02, w: Math.abs(cx(b) - cx(a)) + (b < a ? 0 : 1.2), h: rh * 0.7, valign: "bottom", fontFace: BODY, fontSize: 10, color: C.text1, margin: 0, isTextBox: true });
      }
    });
  },
];

// ---------- rendering ----------
const warnings = [];
let mermaidCounter = 0;
sections.forEach((src, idx) => {
  const sl = parseSlide(src);
  const n = idx + 1;
  if (idx === 0) {
    const s = pres.addSlide({ masterName: "TITLE_DARK" });
    s.addText(sl.title, { x: 0.7, y: 1.4, w: 8.6, h: 1.0, fontFace: HEAD, fontSize: 54, bold: true, color: C.background1, margin: 0, isTextBox: true });
    let y = 2.5;
    for (const b of sl.blocks) {
      if (b.t === "tag") { s.addText(b.text.replace(/`/g, ""), { x: 0.7, y, w: 8.6, h: 0.6, fontFace: HEAD, fontSize: 24, color: C.accent1, margin: 0, isTextBox: true }); y += 0.8; }
      else if (b.t === "para") { s.addText(runs(b.text, { color: C.background2, fontSize: 16 }), { x: 0.7, y, w: 8.6, h: 0.4, fontFace: BODY, margin: 0, isTextBox: true }); y += 0.5; }
    }
    [[0.7, C.accent1], [1.15, C.accent2], [1.6, C.accent3]].forEach(([x, col]) => s.addShape(pres.ShapeType.roundRect, { x, y: 4.6, w: 0.35, h: 0.35, rectRadius: 0.05, fill: { color: col }, line: { color: col, width: 0 } }));
    if (sl.notes) s.addNotes(sl.notes);
    return;
  }
  const s = pres.addSlide({ masterName: "CONTENT" });
  const tfs = sl.title.length > 42 ? 24 : 28;
  s.addText(sl.title.replace(/`/g, ""), { x: X0, y: 0.28, w: W, h: 0.7, fontFace: HEAD, fontSize: tfs, bold: true, color: C.text1, valign: "middle", margin: 0, isTextBox: true, fit: "shrink" });

  const blocks = sl.blocks;
  if (sl.title === "Roadmap") {
    const rows = blocks.find(b => b.t === "table").rows.slice(1);
    const cw = (W - 0.3 * (rows.length - 1)) / rows.length;
    rows.forEach((r, i) => {
      const x = X0 + i * (cw + 0.3), y = 1.5;
      s.addShape(pres.ShapeType.roundRect, { x, y, w: cw, h: 3.0, rectRadius: 0.08, fill: { color: C.background1 }, line: { color: "D5DCE5", width: 0.75 } });
      s.addShape(pres.ShapeType.ellipse, { x: x + 0.2, y: y + 0.2, w: 0.5, h: 0.5, fill: { color: i === rows.length - 1 ? C.accent2 : C.accent1 }, line: { color: C.accent1, width: 0 } });
      s.addText(r[0], { x: x + 0.2, y: y + 0.2, w: 0.5, h: 0.5, align: "center", valign: "middle", fontFace: HEAD, fontSize: 16, bold: true, color: C.background1, margin: 0, isTextBox: true });
      s.addText(runs(r[1], { fontSize: 15, color: C.text1, bold: true }), { x: x + 0.2, y: y + 0.9, w: cw - 0.4, h: 1.2, valign: "top", fontFace: BODY, margin: 0, isTextBox: true });
      s.addText([{ text: "Exit check: ", options: { bold: true, color: C.accent1 } }, ...runs(r[2], { color: C.text1 })], { x: x + 0.2, y: y + 2.1, w: cw - 0.4, h: 0.8, valign: "top", fontFace: BODY, fontSize: 13, margin: 0, isTextBox: true });
    });
    if (sl.notes) s.addNotes(sl.notes);
    return;
  }
  const avail = YMAX - Y0;
  const gap = 0.1;
  const hasDiagram = blocks.some(b => b.t === "mermaid");
  // natural heights at scale 1
  const base = { list: 15, para: 14, sub: 16, table: 12, code: 11.5 }, cap = { list: 18, para: 17, sub: 18, table: 14, code: 12 };
  let sizes = base;
  const measure = sc => {
    sizes = Object.fromEntries(Object.keys(base).map(k => [k, Math.min(cap[k], base[k] * sc)]));
    let tot = 0; const hs = [];
    for (const b of blocks) {
      let h = 0;
      if (b.t === "list") h = hList(b, sizes.list, W);
      else if (b.t === "para") h = lines(weight(b.text), W, sizes.para) * sizes.para * 1.2 / 72 + 0.05;
      else if (b.t === "sub") h = sizes.sub * 1.3 / 72 + 0.05;
      else if (b.t === "table") h = b.rows[0][0] === "Phase" ? 1.45 : hTable(b, sizes.table, W);
      else if (b.t === "code") h = hCode(b, codeFs(b, W, sizes.code));
      else if (b.t === "mermaid") h = 0;
      hs.push(h); tot += h + gap;
    }
    return { tot, hs };
  };
  // diagram height: what is left, within 2.2..3.9
  const DIAG_H = [2.9, 2.45, 2.75, 3.0];
  const diagH = hasDiagram ? DIAG_H[mermaidCounter] : 0;
  let sc = 1.25, m = measure(sc);
  while (m.tot + diagH > avail && sc > 0.92) { sc -= 0.03; m = measure(sc); }
  if (m.tot + diagH > avail) warnings.push(`slide ${n} "${sl.title}" may overflow (need ${(m.tot + diagH).toFixed(2)} in, have ${avail.toFixed(2)})`);

  let y = Y0;
  blocks.forEach((b, bi) => {
    const h = m.hs[bi];
    if (b.t === "sub") {
      s.addText(b.text, { x: X0, y, w: W, h, fontFace: HEAD, fontSize: sizes.sub, bold: true, color: C.accent1, valign: "middle", margin: 0, isTextBox: true });
      y += h + gap;
    } else if (b.t === "para") {
      s.addText(runs(b.text, { fontSize: sizes.para, color: C.text1 }), { x: X0, y, w: W, h, fontFace: BODY, valign: "top", margin: 0, isTextBox: true });
      y += h + gap;
    } else if (b.t === "list") {
      const items = [];
      b.items.forEach((it, k) => {
        const fs = it.level ? sizes.list - 1 : sizes.list;
        const rs = runs(it.text, { fontSize: fs, color: C.text1 });
        rs.forEach((r, ri) => {
          const o = { ...r.options };
          if (ri === 0) { o.bullet = it.num ? { type: "number" } : true; o.indentLevel = it.level; o.paraSpaceAfter = fs * 0.3; }
          if (ri === rs.length - 1 && k < b.items.length - 1) o.breakLine = true;
          items.push({ text: r.text, options: o });
        });
      });
      s.addText(items, { x: X0, y, w: W, h, fontFace: BODY, valign: "top", margin: 0, isTextBox: true });
      y += h + gap;
    } else if (b.t === "table" && b.rows[0][0] === "Phase") {
      const rows = b.rows.slice(1), cw = (W - 0.25 * (rows.length - 1)) / rows.length;
      rows.forEach((r, i) => {
        const x = X0 + i * (cw + 0.25);
        s.addShape(pres.ShapeType.roundRect, { x, y, w: cw, h: 1.3, rectRadius: 0.08, fill: { color: C.background1 }, line: { color: "D5DCE5", width: 0.75 } });
        s.addShape(pres.ShapeType.ellipse, { x: x + 0.15, y: y + 0.15, w: 0.42, h: 0.42, fill: { color: i === rows.length - 1 ? C.accent2 : C.accent1 }, line: { color: C.accent1, width: 0 } });
        s.addText(r[0], { x: x + 0.15, y: y + 0.15, w: 0.42, h: 0.42, align: "center", valign: "middle", fontFace: HEAD, fontSize: 14, bold: true, color: C.background1, margin: 0, isTextBox: true });
        s.addText(r[1], { x: x + 0.7, y: y + 0.15, w: cw - 0.8, h: 0.42, valign: "middle", fontFace: HEAD, fontSize: 16, bold: true, color: C.text1, margin: 0, isTextBox: true });
        s.addText(r[2], { x: x + 0.15, y: y + 0.7, w: cw - 0.3, h: 0.5, valign: "top", fontFace: BODY, fontSize: 13, color: C.text1, margin: 0, isTextBox: true });
      });
      y += h + gap;
    } else if (b.t === "table") {
      const fs = sizes.table, cols = tableCols(b.rows, W);
      const rows = b.rows.map((r, ri) => r.map(c => ({
        text: runs(c, { fontSize: fs, color: ri === 0 ? C.background1 : C.text1, bold: ri === 0 }),
        options: { fill: { color: ri === 0 ? C.text2 : C.background1 }, valign: "middle" } })));
      s.addTable(rows, { x: X0, y, w: W, colW: cols, border: { type: "solid", color: "D5DCE5", pt: 0.75 }, fontFace: BODY, margin: [0.03, 0.07, 0.03, 0.07] });
      y += h + gap;
    } else if (b.t === "code") {
      const fs = codeFs(b, W, sizes.code);
      s.addShape(pres.ShapeType.roundRect, { x: X0, y, w: W, h, rectRadius: 0.05, fill: { color: "FFFFFF" }, line: { color: "D5DCE5", width: 0.75 } });
      s.addText(b.lines.join("\n"), { x: X0 + 0.12, y: y + 0.08, w: W - 0.24, h: h - 0.16, fontFace: MONO, fontSize: fs, color: C.text1, valign: "top", margin: 0, isTextBox: true });
      y += h + gap;
    } else if (b.t === "mermaid") {
      DIAGRAMS[mermaidCounter++](s, X0, y, W, diagH);
      y += diagH + gap;
    }
  });
  if (sl.notes) s.addNotes(sl.notes);
});

(async () => {
  const out = path.join(__dirname, "figma2code_presentation.pptx");
  await pres.writeFile({ fileName: out });
  await applyTheme(out, THEME);
  console.log("slides:", sections.length, "| diagrams used:", mermaidCounter);
  warnings.forEach(w => console.log("WARN", w));
})();
