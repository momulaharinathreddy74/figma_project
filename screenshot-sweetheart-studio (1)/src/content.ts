// Single source of truth for ALL copy, placeholders, data and links.
// Search for "[PLACEHOLDER" to find everything that needs a real value.

export const APP_URL = "/app";

export const SOURCE_SCREENSHOT_PATH = ""; // e.g. "/images/source.png"
export const GENERATED_SCREENSHOT_PATH = ""; // e.g. "/images/generated.png"

export const nav = [
  { to: "/", label: "Story" },
  { to: "/technicality", label: "Technicality" },
  { to: "/limits", label: "Limits" },
  { to: "/about", label: "About" },
] as const;

export const site = {
  name: "Vista POC",
  footer: "Vista POC — an internal engineering exercise. Not a product.",
  openApp: "Open the app",
};

export const meta = {
  home: {
    title: "Vista POC — From Figma design to page.json",
    description:
      "How Vista POC turns a Figma dashboard design into a 12 x 12 tile grid, with AI used only for classification.",
  },
  technicality: {
    title: "Technicality — Vista POC",
    description: "Reference for the Vista POC pipeline: plugin, normalizer, classifier, generator, validation and review report.",
  },
  limits: {
    title: "Limits and next steps — Vista POC",
    description: "Honest status of Vista POC, its four known limits and what comes next.",
  },
  about: {
    title: "About — Vista POC",
    description: "Project context, team and how to run Vista POC locally.",
  },
};

export const status = {
  line: "Works end to end · ~90% of exercise scope · not yet scored on unseen designs",
  points: [
    "The pipeline works end to end, and every design tested so far produces a valid page.",
    "About 90% complete against the exercise scope.",
    "It has not yet been scored on fresh, unseen designs.",
  ],
};

export const hero = {
  eyebrow: "Internal engineering project",
  title: "From a Figma dashboard to a working page — with AI doing only the judgement.",
  summary:
    "Vista POC turns a Figma dashboard design into a page.json: a 12 x 12 grid of tiles, each holding a chart or text widget, plus a review report that lists everything the system had to guess.",
  primary: "Read the story",
};

export const problem = {
  title: "The problem",
  body: "Turning a dashboard design into a working page by hand is slow and error-prone. Someone has to read the design, decide what each piece is, and rebuild it in another format — tile by tile.",
  callouts: [
    { title: "Re-building layouts manually", body: "Every tile is measured and placed again by hand." },
    { title: "Losing design intent", body: "Colours, labels and hierarchy drift during translation." },
    { title: "Inconsistent output", body: "Two people rebuilding the same design rarely get the same page." },
  ],
};

export const earlier = {
  title: "Earlier solutions",
  intro: "Broad categories of approaches, described in general terms.",
  note: "[PLACEHOLDER: add cited sources]",
  cards: [
    { name: "Manual rebuild", good: "Full control and human judgement.", short: "Slow, costly and hard to keep consistent." },
    { name: "Rule-based converters", good: "Predictable and fast on familiar structures.", short: "Tend to break when designs deviate from expected patterns." },
    { name: "General design-to-code tools", good: "Can produce markup quickly from many designs.", short: "Usually target code, not a constrained tile format." },
    { name: "Single-prompt LLM generation", good: "Flexible; handles unusual inputs.", short: "Output may be hard to validate or reproduce." },
    { name: "ML / Transformer-based segmentation", good: "Can learn visual groupings.", short: "Often needs training data and still needs a layout step." },
  ],
};

export const approach = {
  title: "Our approach",
  body: "Let AI do only the judgement step — deciding what each component is — and keep everything else deterministic and validated. Extraction, cleaning, layout, widget building and checking are plain code, so the same input always yields the same page, and every guess is written down for review.",
  navigationLabel: "Go to step",
};

export type Step = { n: number; name: string; tag?: "deterministic code" | "AI step"; body: string };
export const pipeline: Step[] = [
  { n: 1, name: "Figma plugin", body: "Extracts the selected frame's layer tree and saves it." },
  { n: 2, name: "Normalizer", tag: "deterministic code", body: "Cleans and enriches that tree: flattens noise, resolves styles, computes geometry." },
  { n: 3, name: "Classifier", tag: "AI step", body: "Decides what each piece is — KPI card, line chart, donut chart, list and so on — from 18 labels, each with a confidence score." },
  { n: 4, name: "Generator", tag: "deterministic code", body: "Lays components out on the 12 x 12 grid, builds a widget per component, fills text, colours and chart values, draws backgrounds, validates against the format rules and writes a review report." },
  { n: 5, name: "Local dashboard", body: "Shows the source design and generated tiles side by side, with review flags split into “Needs attention” and “Info”." },
];

export type Tile = { x: number; y: number; w: number; h: number; type: string; title: string };
export const sampleTiles: Tile[] = [
  { x: 0, y: 0, w: 12, h: 1, type: "text", title: "Page header" },
  { x: 0, y: 1, w: 3, h: 2, type: "kpi", title: "Orders today" },
  { x: 3, y: 1, w: 3, h: 2, type: "kpi", title: "Open tickets" },
  { x: 6, y: 1, w: 3, h: 2, type: "kpi", title: "Avg. response" },
  { x: 9, y: 1, w: 3, h: 2, type: "kpi", title: "Active regions" },
  { x: 0, y: 3, w: 8, h: 5, type: "line", title: "Weekly volume" },
  { x: 8, y: 3, w: 4, h: 5, type: "doughnut2d", title: "Share by channel" },
  { x: 0, y: 8, w: 5, h: 4, type: "column2d", title: "Monthly totals" },
  { x: 5, y: 8, w: 7, h: 4, type: "text", title: "Recent activity" },
];

export const gridExplainer = {
  title: "What the output looks like",
  body: "A page is a 12 x 12 grid. Each tile has a position, a size and one widget. Hover or tap a tile to see its widget type.",
  hint: "Sample tiles — invented, neutral content.",
  caption: "12 columns × 12 rows",
};

export const compare = {
  sourceSlot: "Screenshot slot: source design",
  generatedSlot: "Screenshot slot: generated tiles",
  selectedTile: "Selected tile",
  selectHint: "Hover or tap a tile.",
};

export type BenchmarkFactor = {
  id: string;
  name: string;
  brief: string;
  higherIsBetter: boolean;
  unit: string;
  /** Scale for bar width; a value equal to max fills the track. */
  max: number;
  /** One value per method, same order as benchmark.methods. null = not measured yet. */
  values: (number | null)[];
};

/** true = show the synthetic sample values below; false = treat every value as not measured. */
export const SHOW_SAMPLE_DATA = true;

// Synthetic sample values (0–100), fixed method order. Obviously fake staircases, not results.
const sampleValues: Record<string, number[]> = {
  layout: [20, 34, 48, 62, 76, 90],
  classification: [12, 28, 44, 60, 76, 92],
  valid: [30, 40, 50, 60, 70, 80],
  time: [10, 26, 42, 58, 74, 90],
  cost: [25, 37, 49, 61, 73, 85],
  consistency: [15, 31, 47, 63, 79, 95],
  edits: [8, 24, 40, 56, 72, 88],
};

const shortNames = ["Manual", "Rule-based", "Design-to-code", "Single-prompt LLM", "ML segmentation"];
const unmeasured = () => earlier.cards.map(() => null as number | null).concat([null]);

export const benchmark = {
  title: "How it compares",
  body: "No results yet. This section fills in once the pipeline is scored on unseen designs.",
  navigationLabel: "Go to factor",
  notMeasured: "Not measured yet",
  higher: "higher is better",
  lower: "lower is better",
  /** Same approaches as "Earlier solutions", plus Vista POC (always last, highlighted). */
  methods: [
    ...earlier.cards.map((c, i) => ({ name: c.name, shortName: shortNames[i] ?? c.name })),
    { name: "Vista POC", shortName: "Vista POC" },
  ],
  factors: [
    { id: "layout", name: "Layout fidelity", higherIsBetter: true, brief: "How closely the generated tiles match the position and size of the source design." },
    { id: "classification", name: "Component classification accuracy", higherIsBetter: true, brief: "How often each piece of the design gets the right label, such as KPI card, line chart or donut." },
    { id: "valid", name: "Valid output rate", higherIsBetter: true, brief: "How many generated pages pass the format validation without errors." },
    { id: "time", name: "Time per design", higherIsBetter: false, brief: "How long it takes to get from a saved design to a finished page.json." },
    { id: "cost", name: "Cost per design", higherIsBetter: false, brief: "What it costs, in compute or effort, to produce one page." },
    { id: "consistency", name: "Consistency", higherIsBetter: true, brief: "Whether the same input always produces the same page." },
    { id: "edits", name: "Human edits needed", higherIsBetter: false, brief: "How much manual fixing the output needs before it can be used." },
  ].map((f) => ({
    ...f,
    unit: "[PLACEHOLDER: add unit]",
    max: 100,
    values: SHOW_SAMPLE_DATA ? (sampleValues[f.id] ?? unmeasured()) : unmeasured(),
  })) as BenchmarkFactor[],
  sampleNote: SHOW_SAMPLE_DATA ? "sample value" : "",
};

export const closing = {
  title: "Where it stands",
  body: "A working pipeline that is honest about its gaps. Read the technical detail, the known limits, or try the app.",
};

export const technicality = {
  title: "Technicality",
  intro: "A reference for each stage of the pipeline.",
  model: "Jev",
  labels: ["sidebar_nav", "header", "kpi_card", "line_chart", "donut_chart", "activity_feed", "quick_actions"],
  moreLabels: "+11 more [PLACEHOLDER: add the remaining labels]",
  sections: [
    { id: "plugin", title: "Figma plugin and the saved layer tree", body: ["The plugin reads the selected frame and saves its full layer tree — names, types, geometry, fills, text and nesting — as a file the rest of the pipeline consumes."] },
    { id: "normalizer", title: "Normalizer", body: ["Deterministic code that cleans and enriches the tree: removes empty or hidden layers, resolves styles and colours, and computes absolute geometry for every node."] },
    { id: "classifier", title: "Classifier", body: ["The only AI step. Each candidate component is given one of 18 labels and a confidence score between 0 and 1.", "A label/geometry override check compares the label with the component's shape and size; when they disagree, the geometry wins and the override is recorded in the review report."] },
    { id: "generator", title: "Generator", body: ["Maps components onto the 12 x 12 layout, builds one widget per component, fills in text, colours and chart values from the design, and draws tile backgrounds."] },
    { id: "validation", title: "Validation", body: ["Every page is checked against the format rules before it is written: tile bounds, overlaps, required widget fields and allowed widget types."] },
    { id: "report", title: "Review report", body: ["Everything the system had to guess is listed and split into two groups: “Needs attention” and “Info”."] },
    { id: "dashboard", title: "Dashboard", body: ["A local dashboard shows the source design next to the generated tiles, with the review flags alongside."] },
  ],
  reportCategories: [
    { name: "Rejected legends / bad categories", group: "attention" },
    { name: "Label / geometry overrides and low label confidence", group: "attention" },
    { name: "Unverified templates", group: "attention" },
    { name: "Low-contrast text", group: "info" },
    { name: "Page chrome left out", group: "info" },
    { name: "Unplaced parts", group: "info" },
  ] as const,
  sampleLabel: "Anonymised sample",
  sample: `{
  "page": "sample-overview",
  "grid": { "cols": 12, "rows": 12 },
  "tiles": [
    {
      "id": "t-01",
      "x": 0, "y": 1, "w": 3, "h": 2,
      "widget": {
        "type": "kpi",
        "title": "Orders today",
        "value": "1,204",
        "color": "#1F5F5B"
      }
    },
    {
      "id": "t-02",
      "x": 8, "y": 3, "w": 4, "h": 5,
      "widget": {
        "type": "doughnut2d",
        "title": "Share by channel",
        "data": [
          { "label": "A", "value": 40 },
          { "label": "B", "value": 35 },
          { "label": "C", "value": 25 }
        ]
      }
    }
  ]
}`,
};

export const limits = {
  title: "Limits and next steps",
  intro: "What works, what does not yet, and what comes next.",
  items: [
    { name: "Line and area chart values", today: "Values are placeholders, not read from the design.", fix: "Extract real series values from the design." },
    { name: "Some widget formats unverified", today: "Table and image widgets are produced but not verified against the target platform.", fix: "Verify table and image formats end to end." },
    { name: "Classifier mislabels", today: "Some components get the wrong label; the override check catches part of this.", fix: "Improve classifier accuracy and prompts." },
    { name: "Ungrouped layers", today: "Frames with ungrouped layers are handled only approximately.", fix: "Better grouping heuristics before classification." },
  ],
  next: [
    "Score on fresh unseen designs",
    "Replace placeholder chart values with real data from the design",
    "Verify table and image formats",
    "Improve classifier accuracy",
    "Better handling of ungrouped layers",
  ],
  measuredTitle: "Measured results",
  measured: "[PLACEHOLDER: fill once scored on unseen designs]",
};

export const about = {
  title: "About",
  context:
    "Vista POC was built as a company exercise: “Figma to page.json generation”. The goal was to explore how much of the design-to-page step can be automated reliably, and to be explicit about what still needs a human.",
  team: [
    { name: "[PLACEHOLDER: name]", role: "[PLACEHOLDER: role]" },
    { name: "[PLACEHOLDER: name]", role: "[PLACEHOLDER: role]" },
    { name: "[PLACEHOLDER: name]", role: "[PLACEHOLDER: role]" },
  ],
  runTitle: "How to run it locally",
  run: "[PLACEHOLDER: repo link / steps]",
};
