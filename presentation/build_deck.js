const pptxgen = require("pptxgenjs");
const { applyTheme } = require("/Users/m.harinathreddy/Library/Application Support/Claude/local-agent-mode-sessions/skills-plugin/4fbfceee-75ce-49d8-b1a0-0ddc3836fe3c/5d7f620e-3b58-46e7-ba6c-3facebd943e1/skills/pptx/scripts/apply_theme.js");

const THEME = {
  name: "figma2code",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "0F1B2D", lt1: "FFFFFF", dk2: "1F3A5F", lt2: "EEF2F6",
    accent1: "0E9AA7", accent2: "F5A524", accent3: "5B6B82", accent4: "E4572E", accent5: "7A5CFA", accent6: "2E9E6B",
    hlink: "0E9AA7", folHlink: "5B6B82",
  },
};

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9"; // 10 x 5.625 in
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "figma2code: technical overview";
pres.author = "figma2code";
const C = pres.SchemeColor;

pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: C.text1 },
  objects: [],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.5, y: 0.3, w: 9, h: 0.8, fontFace: THEME.headFontFace, fontSize: 32, bold: true, color: C.text1, align: "left", valign: "middle", margin: 0 }, text: "" } },
  ],
  slideNumber: { x: 9.1, y: 5.2, w: 0.5, h: 0.3, fontFace: THEME.bodyFontFace, fontSize: 10, color: C.accent3 },
});

const body = { fontFace: THEME.bodyFontFace };
function card(s, x, y, w, h, name) {
  s.addShape(pres.ShapeType.roundRect, { x, y, w, h, rectRadius: 0.08, fill: { color: C.background1 }, line: { color: "D5DCE5", width: 0.75 }, objectName: name });
}
function circle(s, x, y, d, text, fill, name) {
  s.addShape(pres.ShapeType.ellipse, { x, y, w: d, h: d, fill: { color: fill }, line: { color: fill, width: 0 }, objectName: name + " circle" });
  s.addText(text, { x, y, w: d, h: d, align: "center", valign: "middle", fontFace: THEME.headFontFace, fontSize: 14, bold: true, color: C.background1, margin: 0, isTextBox: true, objectName: name + " number" });
}
function slide(title, notes, section) {
  const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: section });
  s.addText(title, { placeholder: "title" });
  if (notes) s.addNotes(notes);
  return s;
}

// 1 ── title
pres.addSection({ title: "Intro" });
{
  const s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "Intro" });
  s.addText("figma2code", { x: 0.7, y: 1.5, w: 8.6, h: 1.0, fontFace: THEME.headFontFace, fontSize: 54, bold: true, color: C.background1, margin: 0, isTextBox: true, objectName: "Title" });
  s.addText("From a Figma dashboard to a Vista page.json", { x: 0.7, y: 2.55, w: 8.6, h: 0.6, fontFace: THEME.headFontFace, fontSize: 24, color: C.accent1, margin: 0, isTextBox: true, objectName: "Subtitle" });
  s.addText("Technical overview of the problem and the end-to-end pipeline", { x: 0.7, y: 3.4, w: 8.6, h: 0.4, ...body, fontSize: 16, color: C.background2, margin: 0, isTextBox: true, objectName: "Tagline" });
  // tile motif
  const cols = [[0.7, C.accent1], [1.15, C.accent2], [1.6, C.accent3]];
  cols.forEach(([x, col], i) => s.addShape(pres.ShapeType.roundRect, { x, y: 4.4, w: 0.35, h: 0.35, rectRadius: 0.05, fill: { color: col }, line: { color: col, width: 0 }, objectName: "Tile " + (i + 1) }));
  s.addNotes("This deck covers the problem we solve and how the pipeline works from a Figma frame to a Vista page.json. It is a technical walkthrough.");
}

// 2 ── problem
pres.addSection({ title: "Problem" });
{
  const s = slide("The problem", "Designers draw dashboards in Figma. Vista needs a page.json: a 12 by 12 grid of tiles holding chart, table and text widgets. Doing this by hand is slow and error-prone, so we generate it and flag what needs a person.", "Problem");
  s.addText([
    { text: "Designers deliver dashboards as Figma frames.", options: { bullet: true, breakLine: true } },
    { text: "Vista needs a page.json: tiles on a 12 × 12 grid, each holding a widget.", options: { bullet: true, breakLine: true } },
    { text: "Rebuilding each page by hand is slow and hard to keep consistent.", options: { bullet: true } },
  ], { x: 0.5, y: 1.4, w: 5.0, h: 2.6, ...body, fontSize: 18, color: C.text1, paraSpaceAfter: 10, valign: "top", margin: 0, isTextBox: true, objectName: "Problem points" });
  const stats = [["12 × 12", "grid of tiles per page"], ["3", "chart, table, text widgets"], ["1", "review report with each page"]];
  stats.forEach(([n, l], i) => {
    const y = 1.4 + i * 1.2;
    card(s, 6.0, y, 3.5, 1.05, "Stat card " + (i + 1));
    s.addText(n, { x: 6.2, y: y + 0.1, w: 1.75, h: 0.85, fontFace: THEME.headFontFace, fontSize: 28, bold: true, color: C.accent1, valign: "middle", margin: 0, isTextBox: true, objectName: "Stat " + (i + 1) });
    s.addText(l, { x: 8.0, y: y + 0.1, w: 1.4, h: 0.85, ...body, fontSize: 14, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: "Stat label " + (i + 1) });
  });
  s.addText("Goal: generate the page automatically and say clearly what a person must check.", { x: 0.5, y: 4.3, w: 9, h: 0.5, ...body, fontSize: 16, italic: true, color: C.text2, margin: 0, isTextBox: true, objectName: "Goal" });
}

// 3 ── pipeline
pres.addSection({ title: "Pipeline" });
{
  const s = slide("The pipeline at a glance", "Six stages. A design comes in from Figma, is stored in Supabase, then the FastAPI backend normalizes it, classifies the components and generates the page and a review report.", "Pipeline");
  const steps = [
    ["Figma", "frame", C.accent3], ["Supabase", "designs table", C.accent3], ["Normalize", "normalizer.py", C.accent1],
    ["Classify", "classifier.py", C.accent1], ["Generate", "generator/", C.accent1], ["Output", "page.json + report", C.accent2],
  ];
  const bw = 1.25, gap = 0.3;
  steps.forEach(([t, sub, col], i) => {
    const x = 0.5 + i * (bw + gap);
    s.addShape(pres.ShapeType.roundRect, { x, y: 1.9, w: bw, h: 1.0, rectRadius: 0.08, fill: { color: col }, line: { color: col, width: 0 }, objectName: "Stage " + (i + 1) });
    s.addText(t, { x, y: 1.9, w: bw, h: 1.0, align: "center", valign: "middle", fontFace: THEME.headFontFace, fontSize: 16, bold: true, color: C.background1, margin: 0, isTextBox: true, objectName: "Stage name " + (i + 1) });
    s.addText(sub, { x: x - 0.1, y: 3.0, w: bw + 0.2, h: 0.4, align: "center", ...body, fontSize: 12, color: C.accent3, margin: 0, isTextBox: true, objectName: "Stage caption " + (i + 1) });
    if (i < steps.length - 1) s.addShape(pres.ShapeType.line, { x: x + bw + 0.03, y: 2.4, w: gap - 0.06, h: 0, line: { color: C.text1, width: 1.5, endArrowType: "triangle" }, objectName: "Arrow " + (i + 1) });
  });
  s.addText("One FastAPI process serves the API, the React app at /app, the older dashboard at / and Swagger at /docs.", { x: 0.5, y: 3.9, w: 9, h: 0.7, ...body, fontSize: 16, color: C.text1, margin: 0, isTextBox: true, objectName: "Pipeline note" });
}

// 4 ── getting a design in
{
  const s = slide("Getting a design in", "Two ways in, both write the same row. The plugin extracts the selected frame and saves to Supabase. The link import fetches the frame through the Figma REST API and converts it to the plugin's JSON, so later stages cannot tell them apart.", "Pipeline");
  const cols = [
    ["Figma plugin", C.accent1, ["code.ts walks the selected frame, up to 50 levels deep", "ui.html posts the result straight to Supabase's REST endpoint", "Uses the publishable key from config.local.ts"]],
    ["Figma link (REST API)", C.accent2, ["Paste a frame link; backend calls api.figma.com with FIGMA_TOKEN", "figma_rest/convert.py rewrites it into exactly the plugin's JSON", "An unchanged frame adds no new row"]],
  ];
  cols.forEach(([h, col, pts], i) => {
    const x = 0.5 + i * 4.6;
    card(s, x, 1.4, 4.4, 2.9, "Way in " + (i + 1));
    circle(s, x + 0.25, 1.6, 0.45, String(i + 1), col, "Way in " + (i + 1));
    s.addText(h, { x: x + 0.85, y: 1.6, w: 3.4, h: 0.45, fontFace: THEME.headFontFace, fontSize: 18, bold: true, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: "Way in title " + (i + 1) });
    s.addText(pts.map((t, k) => ({ text: t, options: { bullet: true, breakLine: k < pts.length - 1 } })), { x: x + 0.25, y: 2.25, w: 3.95, h: 1.9, ...body, fontSize: 14, color: C.text1, paraSpaceAfter: 6, valign: "top", margin: 0, isTextBox: true, objectName: "Way in points " + (i + 1) });
  });
  s.addText("Both paths store the same columns, so everything after this point is identical.", { x: 0.5, y: 4.55, w: 9, h: 0.4, ...body, fontSize: 14, italic: true, color: C.text2, margin: 0, isTextBox: true, objectName: "Way in note" });
}

// 5 ── storage
{
  const s = slide("Storage: the designs table", "Supabase stores one row per extracted frame. raw_json holds the Figma node tree. Only the backend and the plugin talk to Supabase; the front end never does.", "Pipeline");
  const rows = [["id", "design id"], ["name, figma_node_id", "frame name and Figma node"], ["file_name, page_name", "where it came from"], ["raw_json", "the Figma node tree"], ["extracted_at, created_at", "timestamps"]];
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 }, fontFace: THEME.bodyFontFace, fontSize: 14 } });
  s.addTable([[hdr("Column"), hdr("Holds")], ...rows.map(([a, b]) => [
    { text: a, options: { fontFace: "Courier New", fontSize: 13, color: C.text1, fill: { color: C.background1 } } },
    { text: b, options: { fontFace: THEME.bodyFontFace, fontSize: 14, color: C.text1, fill: { color: C.background1 } } }])],
    { x: 0.5, y: 1.4, w: 5.6, colW: [3.0, 2.6], rowH: 0.45, border: { type: "solid", color: "D5DCE5", pt: 0.75 }, margin: [0, 0.1, 0, 0.1], valign: "middle", objectName: "Designs table" });
  card(s, 6.4, 1.4, 3.1, 2.7, "Storage notes card");
  s.addText([
    { text: "Plugin and link import write the same columns.", options: { bullet: true, breakLine: true } },
    { text: "Older rows keep the tree in design_json; the backend accepts either.", options: { bullet: true, breakLine: true } },
    { text: "The front end only calls the backend API.", options: { bullet: true } },
  ], { x: 6.6, y: 1.55, w: 2.75, h: 2.4, ...body, fontSize: 14, color: C.text1, paraSpaceAfter: 6, valign: "top", margin: 0, isTextBox: true, objectName: "Storage notes" });
}

// 6 ── normalize
pres.addSection({ title: "Backend stages" });
{
  const s = slide("Step 1: Normalize", "Raw Figma JSON has text scattered in leaf TEXT nodes deep in the tree. The normalizer bubbles every descendant text up to each ancestor so the classifier can read a frame's text without recursing.", "Backend stages");
  card(s, 0.5, 1.4, 4.3, 2.9, "Before card");
  s.addText("Raw Figma tree", { x: 0.7, y: 1.5, w: 3.9, h: 0.35, ...body, fontSize: 14, bold: true, color: C.accent3, margin: 0, isTextBox: true, objectName: "Before label" });
  s.addText("Frame “KPI Card”\n  ├─ Text “Total Orders”\n  ├─ Text “75”\n  └─ Frame\n       └─ Text “4% (30 days)”", { x: 0.7, y: 1.95, w: 3.9, h: 2.1, fontFace: "Courier New", fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: "Before tree" });
  s.addShape(pres.ShapeType.line, { x: 4.9, y: 2.85, w: 0.4, h: 0, line: { color: C.text1, width: 1.5, endArrowType: "triangle" }, objectName: "Arrow" });
  card(s, 5.4, 1.4, 4.1, 2.9, "After card");
  s.addText("Normalized node", { x: 5.6, y: 1.5, w: 3.7, h: 0.35, ...body, fontSize: 14, bold: true, color: C.accent1, margin: 0, isTextBox: true, objectName: "After label" });
  s.addText('texts: [\n  "Total Orders",\n  "75",\n  "4% (30 days)"\n]\n+ position, size, layout, style', { x: 5.6, y: 1.95, w: 3.7, h: 2.1, fontFace: "Courier New", fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: "After node" });
  s.addText("Every parent gets a de-duplicated list of all text in its subtree.", { x: 0.5, y: 4.55, w: 9, h: 0.4, ...body, fontSize: 14, italic: true, color: C.text2, margin: 0, isTextBox: true, objectName: "Normalize note" });
}

// 7 ── classify
{
  const s = slide("Step 2: Classify", "Each node gets two answers from Jev, the TypeSafe AI model: what it is (a label) and how it is built (single widget, layout container or widget part). A top-down walk uses both to decide which nodes become components.", "Backend stages");
  card(s, 0.5, 1.4, 4.3, 2.9, "Two answers card");
  s.addText("Two questions per node", { x: 0.7, y: 1.5, w: 3.9, h: 0.4, fontFace: THEME.headFontFace, fontSize: 18, bold: true, color: C.text1, margin: 0, isTextBox: true, objectName: "Two questions title" });
  s.addText([
    { text: "Label: kpi_card, bar_chart, line_chart, table, header, sidebar_nav, other …", options: { bullet: true, breakLine: true } },
    { text: "Structure: single_widget, layout_container or widget_part", options: { bullet: true, breakLine: true } },
    { text: "Requests run in parallel; every answer has a confidence", options: { bullet: true } },
  ], { x: 0.7, y: 2.0, w: 3.9, h: 2.2, ...body, fontSize: 14, color: C.text1, paraSpaceAfter: 6, valign: "top", margin: 0, isTextBox: true, objectName: "Two questions points" });
  const flow = [["Classify node", C.accent1], ["Look at children", C.accent1], ["Commit as one widget", C.accent2], ["…or descend", C.accent3]];
  flow.forEach(([t, col], i) => {
    const y = 1.4 + i * 0.75;
    s.addShape(pres.ShapeType.roundRect, { x: 5.4, y, w: 4.1, h: 0.6, rectRadius: 0.08, fill: { color: col }, line: { color: col, width: 0 }, objectName: "Walk step " + (i + 1) });
    s.addText(t, { x: 5.4, y, w: 4.1, h: 0.6, align: "center", valign: "middle", ...body, fontSize: 16, bold: true, color: C.background1, margin: 0, isTextBox: true, objectName: "Walk step text " + (i + 1) });
  });
  s.addText("Top-down walk from the root: classify, look ahead, then commit or descend.", { x: 0.5, y: 4.55, w: 9, h: 0.4, ...body, fontSize: 14, italic: true, color: C.text2, margin: 0, isTextBox: true, objectName: "Classify note" });
}

// 8 ── classify rules
{
  const s = slide("Rules around the classifier", "Jev alone makes mistakes, so code rules guard the walk. A container is split only if at least two children look like widgets; page chrome stays whole; a table drawn as stacked strips stays one component; flat frames are regrouped first. Results are cached per design.", "Backend stages");
  const cards = [
    ["Look-ahead", "A container is split only when 2 or more children are widget-like."],
    ["Atomic chrome", "A confident header, sidebar or filter bar is one component."],
    ["Stacked table", "Touching, equal-width strips under a table stay one table."],
    ["Regroup + cache", "Flat frames are regrouped first; results are cached per design."],
  ];
  cards.forEach(([h, t], i) => {
    const x = 0.5 + (i % 2) * 4.6, y = 1.4 + Math.floor(i / 2) * 1.6;
    card(s, x, y, 4.4, 1.4, "Rule card " + (i + 1));
    circle(s, x + 0.2, y + 0.2, 0.42, String(i + 1), C.accent1, "Rule " + (i + 1));
    s.addText(h, { x: x + 0.8, y: y + 0.15, w: 3.4, h: 0.5, fontFace: THEME.headFontFace, fontSize: 16, bold: true, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: "Rule title " + (i + 1) });
    s.addText(t, { x: x + 0.2, y: y + 0.72, w: 4.0, h: 0.6, ...body, fontSize: 14, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: "Rule text " + (i + 1) });
  });
}

// 9 ── backends
{
  const s = slide("Where labels come from", "The backend can classify four ways. Auto, the default, uses Jev to find the components and, once a trained model exists, the model to label them. The rule-based extractor path is a comparison mode.", "Backend stages");
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 }, fontFace: THEME.bodyFontFace, fontSize: 14 } });
  const cell = (t, mono) => ({ text: t, options: { fontFace: mono ? "Courier New" : THEME.bodyFontFace, fontSize: mono ? 13 : 14, color: C.text1, fill: { color: C.background1 } } });
  s.addTable([[hdr("Backend"), hdr("Components from"), hdr("Labels from")],
    [cell("auto (default)", true), cell("Jev"), cell("Trained model if present, else Jev")],
    [cell("jev", true), cell("Jev"), cell("Jev")],
    [cell("jev_ml", true), cell("Jev"), cell("Trained model")],
    [cell("ml", true), cell("Rule-based extractor"), cell("Trained model")],
    [cell("labels", true), cell("Rule-based extractor"), cell("Stored label CSV")]],
    { x: 0.5, y: 1.4, w: 9, colW: [2.2, 3.0, 3.8], rowH: 0.46, border: { type: "solid", color: "D5DCE5", pt: 0.75 }, margin: [0, 0.12, 0, 0.12], valign: "middle", objectName: "Backends table" });
  s.addText("Set with CLASSIFIER_BACKEND in .env, or per request with ?classifier=. Every backend returns the same {widgets, parts, skeleton}, so the generator does not change.", { x: 0.5, y: 4.4, w: 9, h: 0.6, ...body, fontSize: 14, italic: true, color: C.text2, margin: 0, isTextBox: true, objectName: "Backends note" });
}

// 10 ── generate steps
{
  const s = slide("Step 3: Generate", "The generator turns classified components and the raw tree into a Vista page.json, in seven stages, ending with validation and a review report.", "Backend stages");
  const steps = ["Components", "Grid", "Widgets", "Chart geometry", "Backgrounds", "Page metadata", "Checks + report"];
  steps.forEach((t, i) => {
    const col = i % 4, row = Math.floor(i / 4);
    const x = 0.5 + col * 2.3, y = 1.5 + row * 1.7;
    card(s, x, y, 2.1, 1.4, "Generate stage " + (i + 1));
    circle(s, x + 0.15, y + 0.15, 0.42, String(i + 1), i === 6 ? C.accent2 : C.accent1, "Generate " + (i + 1));
    s.addText(t, { x: x + 0.15, y: y + 0.7, w: 1.8, h: 0.55, ...body, fontSize: 16, bold: true, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: "Generate name " + (i + 1) });
  });
  s.addText("Components absorb loose text and parts; the page is cut along whitespace into bands and columns.", { x: 0.5 + 2.3 * 3 - 0.0, y: 3.2, w: 2.1, h: 1.4, ...body, fontSize: 12, italic: true, color: C.text2, valign: "middle", margin: 0, isTextBox: true, objectName: "Generate note" });
}

// 11 ── grid + widgets
{
  const s = slide("Grid and widgets", "Pixel boxes are mapped to tiles on a 12 by 12 grid with largest-remainder rounding. Each classifier label maps to a widget family. Chart values are read only where the design contains them; line and area charts get placeholder values.", "Backend stages");
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 }, fontFace: THEME.bodyFontFace, fontSize: 14 } });
  const cell = (t, mono) => ({ text: t, options: { fontFace: mono ? "Courier New" : THEME.bodyFontFace, fontSize: mono ? 13 : 14, color: C.text1, fill: { color: C.background1 } } });
  s.addTable([[hdr("Label"), hdr("Widget")],
    [cell("kpi_card, header", true), cell("column2d text panel")],
    [cell("line_chart", true), cell("line")],
    [cell("bar_chart", true), cell("column2d / bar2d")],
    [cell("donut_chart", true), cell("doughnut2d")],
    [cell("table", true), cell("table")],
    [cell("progress_widget", true), cell("bar2d 30% + msBar2d 70%")]],
    { x: 0.5, y: 1.4, w: 5.6, colW: [2.5, 3.1], rowH: 0.45, border: { type: "solid", color: "D5DCE5", pt: 0.75 }, margin: [0, 0.1, 0, 0.1], valign: "middle", objectName: "Widget table" });
  card(s, 6.4, 1.4, 3.1, 3.15, "Grid card");
  s.addText("Grid", { x: 6.6, y: 1.5, w: 2.7, h: 0.4, fontFace: THEME.headFontFace, fontSize: 18, bold: true, color: C.text1, margin: 0, isTextBox: true, objectName: "Grid title" });
  s.addText([
    { text: "Cut along whitespace: bands, then columns", options: { bullet: true, breakLine: true } },
    { text: "12 columns and rows split by pixel size", options: { bullet: true, breakLine: true } },
    { text: "Tiles emitted in flow order", options: { bullet: true } },
  ], { x: 6.6, y: 2.0, w: 2.75, h: 2.4, ...body, fontSize: 14, color: C.text1, paraSpaceAfter: 6, valign: "top", margin: 0, isTextBox: true, objectName: "Grid points" });
}

// 12 ── output
pres.addSection({ title: "Output" });
{
  const s = slide("Output: page + review report", "The result is the page.json plus a report that says what a person must check. The page is validated against the Vista guide rules. A package step places page.json at the Vista path and builds a zip for several designs.", "Output");
  card(s, 0.5, 1.4, 4.4, 2.9, "Page card");
  s.addText("page.json", { x: 0.7, y: 1.5, w: 4.0, h: 0.4, fontFace: THEME.headFontFace, fontSize: 18, bold: true, color: C.accent1, margin: 0, isTextBox: true, objectName: "Page title" });
  s.addText([
    { text: "Vista keys only: tiles and widgets", options: { bullet: true, breakLine: true } },
    { text: "Validated against the Vista guide rules", options: { bullet: true, breakLine: true } },
    { text: "Packaged at the Vista path; several designs go into one zip", options: { bullet: true } },
  ], { x: 0.7, y: 2.0, w: 4.0, h: 2.2, ...body, fontSize: 14, color: C.text1, paraSpaceAfter: 6, valign: "top", margin: 0, isTextBox: true, objectName: "Page points" });
  card(s, 5.1, 1.4, 4.4, 2.9, "Report card");
  s.addText("Review report", { x: 5.3, y: 1.5, w: 4.0, h: 0.4, fontFace: THEME.headFontFace, fontSize: 18, bold: true, color: C.accent2, margin: 0, isTextBox: true, objectName: "Report title" });
  s.addText([
    { text: "needs_review components, with reasons", options: { bullet: true, breakLine: true } },
    { text: "Low text contrast, unplaced parts, invalid categories", options: { bullet: true, breakLine: true } },
    { text: "Where each chart's values came from (value_sources)", options: { bullet: true } },
  ], { x: 5.3, y: 2.0, w: 4.0, h: 2.2, ...body, fontSize: 14, color: C.text1, paraSpaceAfter: 6, valign: "top", margin: 0, isTextBox: true, objectName: "Report points" });
  s.addText("The React app shows both side by side: source frame, generated tiles and the grouped report.", { x: 0.5, y: 4.55, w: 9, h: 0.4, ...body, fontSize: 14, italic: true, color: C.text2, margin: 0, isTextBox: true, objectName: "Output note" });
}

// 13 ── limits
{
  const s = slide("Known limits and next steps", "These come from the project's own docs. Nothing has been rendered by a real Vista runtime yet, many thresholds were tuned on a few designs, and Jev output varies between fresh runs, which is why results are cached.", "Output");
  card(s, 0.5, 1.4, 4.4, 3.1, "Limits card");
  s.addText("Known limits", { x: 0.7, y: 1.5, w: 4.0, h: 0.4, fontFace: THEME.headFontFace, fontSize: 18, bold: true, color: C.accent4, margin: 0, isTextBox: true, objectName: "Limits title" });
  s.addText([
    { text: "No Vista runtime to confirm the output against", options: { bullet: true, breakLine: true } },
    { text: "Thresholds tuned on a small set of designs", options: { bullet: true, breakLine: true } },
    { text: "Jev answers vary between fresh runs", options: { bullet: true, breakLine: true } },
    { text: "Line and area charts get placeholder values", options: { bullet: true } },
  ], { x: 0.7, y: 2.0, w: 4.0, h: 2.4, ...body, fontSize: 14, color: C.text1, paraSpaceAfter: 6, valign: "top", margin: 0, isTextBox: true, objectName: "Limits points" });
  card(s, 5.1, 1.4, 4.4, 3.1, "Next card");
  s.addText("Next steps", { x: 5.3, y: 1.5, w: 4.0, h: 0.4, fontFace: THEME.headFontFace, fontSize: 18, bold: true, color: C.accent6, margin: 0, isTextBox: true, objectName: "Next title" });
  s.addText([
    { text: "Check pages in a real Vista runtime", options: { bullet: true, breakLine: true } },
    { text: "Calibrate thresholds on many more designs", options: { bullet: true, breakLine: true } },
    { text: "Reduce reliance on Jev with the trained model", options: { bullet: true, breakLine: true } },
    { text: "Tighten security before real data (open access today)", options: { bullet: true } },
  ], { x: 5.3, y: 2.0, w: 4.0, h: 2.4, ...body, fontSize: 14, color: C.text1, paraSpaceAfter: 6, valign: "top", margin: 0, isTextBox: true, objectName: "Next points" });
}

(async () => {
  await pres.writeFile({ fileName: "figma2code_technical_overview.pptx" });
  await applyTheme("figma2code_technical_overview.pptx", THEME);
  console.log("done");
})();
