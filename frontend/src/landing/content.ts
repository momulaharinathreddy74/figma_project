// Single source of truth for the landing pages (/, /technicality, /limits, /about).
// Every fact here is taken from the repository's README and code. Numbers are only the ones that can be traced to a
// script or a saved result; anything else says "not measured yet". The designs shown on these pages are invented.

/** Where "Open the app" goes. */
export const APP_URL = "/app";

export const nav = [
  { to: "/", label: "Story" },
  { to: "/technicality", label: "Technicality" },
  { to: "/limits", label: "Limits" },
  { to: "/about", label: "About" },
] as const;

export const site = {
  name: "Vista POC",
  footer: "Vista POC. A proof of concept: Figma dashboard designs to a 12 × 12 tile page.json.",
  openApp: "Open the app",
  openAppHint: "Open the app",
};

export const meta = {
  home: {
    title: "Vista POC — From a Figma design to page.json",
    description:
      "Vista POC turns a Figma dashboard design into a 12 × 12 tile page.json. A model decides what each piece is; plain code does the rest.",
  },
  technicality: {
    title: "Technicality — Vista POC",
    description: "How Vista POC works: plugin and REST import, normalizer, Jev classifier, ML model, generator, validation, review report, stack and settings.",
  },
  limits: {
    title: "Limits and next steps — Vista POC",
    description: "What works, what does not yet, the known limits of Vista POC and what has been measured.",
  },
  about: {
    title: "About — Vista POC",
    description: "What problem Vista POC solves, how it works in plain terms, what the app does, who built it and how to run it locally.",
  },
};

export const status = {
  line: "Runs end to end · page.json quality not yet scored on unseen designs",
  works: [
    "A design comes in through the Figma plugin or a pasted Figma link and is saved in Supabase.",
    "The pipeline turns it into a page.json and a review report. Pages generated from the 72 saved designs all passed the format validation, with 0 errors.",
    "Everything the system had to guess is written down in the review report.",
    "The app lists designs with a status, shows each one next to its generated tiles, and packages pages for the Vista static API.",
  ],
  notYet: [
    "page.json quality has not been scored on unseen designs.",
    "Nothing has been checked against a Vista runtime: no generated page has been rendered by Vista.",
    "Line and area chart values are placeholders.",
    "Four widget types are not built (see Limits).",
  ],
};

export const hero = {
  eyebrow: "Proof of concept",
  title: "From a Figma dashboard to a working page. A model decides what each piece is; plain code does the rest.",
  summary:
    "Vista POC turns a Figma dashboard design into a page.json: a 12 × 12 grid of tiles, each holding a chart, table or text widget, plus a review report that lists everything the system had to guess.",
  primary: "Read the story",
};

export const heroFacts: { label: string; value: string }[] = [
  { label: "Designs saved", value: "72" },
  { label: "Nodes processed", value: "22 k" },
  { label: "Pages generated", value: "72" },
  { label: "Format errors", value: "0" },
];

export const showcaseCopy = {
  tile: "Tile",
  classified: "Classified as",
  placed: "Placed at",
  from: "Source size",
  source: "Source frame",
  generated: "Generated page",
  pause: "Pause",
  play: "Play",
  note: "The pie and donut arcs are rebuilt from their legends (arc angles are not saved). The line and area charts are rebuilt from their saved segments, joined end to end.",
  summary: ({ components, tiles, widgets, attention }: { components: number; tiles: number; widgets: number; attention: number }) =>
    `${components} source components → ${tiles} tiles · ${widgets} widgets · ${attention === 1 ? "1 item needs attention" : `${attention} items need attention`}`,
};

export const problem = {
  title: "The problem",
  body: "Turning a dashboard design into a working page by hand is slow and error-prone. Someone has to read the design, decide what each piece is, and rebuild it in another format, tile by tile.",
  callouts: [
    { title: "Re-building layouts manually", body: "Every tile is measured and placed again by hand." },
    { title: "Losing design intent", body: "Colours, labels and hierarchy drift during translation." },
    { title: "Inconsistent output", body: "Two people rebuilding the same design rarely get the same page." },
  ],
};

export const earlier = {
  title: "Earlier approaches",
  intro: "Broad categories of approach, described in general terms.",
  note: "This is not a review of named products.",
  cards: [
    { name: "Manual rebuild", good: "Full control and human judgement.", short: "Slow, costly and hard to keep consistent." },
    { name: "Rule-based converters", good: "Predictable and fast on familiar structures.", short: "Tend to break when designs deviate from expected patterns." },
    { name: "General design-to-code tools", good: "Can produce markup quickly from many designs.", short: "Usually target code, not a constrained tile format." },
    { name: "Single-prompt LLM generation", good: "Flexible; handles unusual inputs.", short: "Output may be hard to validate or reproduce." },
    { name: "ML / Transformer-based segmentation", good: "Can learn visual groupings.", short: "Often needs training data and still needs a layout step." },
  ],
};

export const approach = {
  title: "How it works",
  body: "A model does only the judgement step: deciding what each component is. Everything else (reading the design, cleaning it, laying it out, building widgets, checking them) is plain code. The same classification always gives the same page, and every guess is written down for review.",
  navigationLabel: "Go to step",
};

export type StepIllustration = "extract" | "store" | "clean" | "regroup" | "label" | "model" | "grid" | "review";
export type Step = {
  n: number;
  name: string;
  tag?: "deterministic code" | "AI step" | "trained model";
  body: string;
  illus: StepIllustration;
};

export const pipeline: Step[] = [
  {
    n: 1, name: "Figma plugin or pasted link", illus: "extract",
    body: "A TypeScript plugin extracts the selected frame's layer tree. Or paste a frame's link: the backend reads it through the Figma REST API and converts it to the plugin's format, so both routes save the same design.",
  },
  {
    n: 2, name: "Supabase", illus: "store",
    body: "Each design is saved as one row: the frame's name and node id, the file and page name, and the full layer tree as JSON. Every later step reads from there.",
  },
  {
    n: 3, name: "Normalizer", tag: "deterministic code", illus: "clean",
    body: "Walks the layer tree and gives every node its position, size, auto-layout and style. Every parent also gets the deduplicated text of everything beneath it, so a frame already knows all the text it shows.",
  },
  {
    n: 4, name: "Regroup", tag: "deterministic code", illus: "regroup",
    body: "Only for mostly flat frames, where nothing is grouped into cards. Each large filled rectangle and the siblings lying inside it are wrapped into one synthetic frame, so there is something to classify.",
  },
  {
    n: 5, name: "Jev classifier", tag: "AI step", illus: "label",
    body: "Walks the tree from the root. For each node, Jev (TypeSafe AI) answers two questions: which of 22 labels it is, and whether it is a single widget, a layout container or a widget part. That decides which nodes become components.",
  },
  {
    n: 6, name: "ML model", tag: "trained model", illus: "model",
    body: "A small four-class model (kpi_card, chart, table, other) trained on 72 labelled designs renames Jev's components. It mainly puts back together tables that Jev cut into one widget per row. Jev's finer labels, such as header or a chart's type, are kept.",
  },
  {
    n: 7, name: "Generator", tag: "deterministic code", illus: "grid",
    body: "Cuts the page along whitespace gaps onto the 12 × 12 grid, builds one widget per component, fills text, colours and chart values from the design, and draws tile backgrounds.",
  },
  {
    n: 8, name: "page.json and review report", tag: "deterministic code", illus: "review",
    body: "The page is validated against the format rules and written with a review report. The report lists what needs attention and what is only worth a look.",
  },
];

export type Tile = { x: number; y: number; w: number; h: number; type: string; title: string };
/** The tiles the generator placed for the design shown in section 04 (Dashboard 11), as it produced them. */
export const sampleTiles: Tile[] = [
  { x: 0, y: 0, w: 12, h: 1, type: "column2d", title: "VERDANT / 11 / CHART ATLAS" },
  { x: 0, y: 1, w: 4, h: 3, type: "doughnut2d", title: "Channel share" },
  { x: 4, y: 1, w: 4, h: 3, type: "column2d", title: "Delivery composition" },
  { x: 8, y: 1, w: 4, h: 3, type: "column2d", title: "Partner comparison" },
  { x: 0, y: 4, w: 4, h: 3, type: "line", title: "Cumulative demand" },
  { x: 4, y: 4, w: 4, h: 3, type: "line", title: "Portfolio trajectories" },
  { x: 8, y: 4, w: 4, h: 3, type: "doughnut2d", title: "Activation mix" },
  { x: 0, y: 7, w: 4, h: 4, type: "column2d", title: "Cycle throughput" },
  { x: 4, y: 7, w: 4, h: 4, type: "table", title: "Retention cohorts" },
  { x: 8, y: 7, w: 4, h: 4, type: "line", title: "Yield trend" },
];

export const gridExplainer = {
  title: "What the output looks like",
  body: "A page is a 12 × 12 grid. Each tile has a position, a size and one widget. Hover or tap a tile to see its widget type.",
  hint: "A real saved design, as the pipeline produced it.",
  caption: "12 columns × 12 rows",
};

export const compare = {
  sourceSlot: "Source design (invented)",
  generatedSlot: "Generated tiles",
  selectedTile: "Selected tile",
  selectHint: "Hover or tap a tile.",
};

// What has been measured, and what has not. Nothing here is estimated.
export type Measurement = { id: string; name: string; result: string; detail: string[]; note: string };

export const measured = {
  title: "What has been measured",
  body: "Only results that come from a script or a saved check are shown. Everything else is listed as not measured yet.",
  items: [
    {
      id: "rest",
      name: "Figma REST import fidelity",
      result: "72 saved designs · 30 live frames",
      detail: [
        "72 saved designs (22,184 nodes): rewritten the way the REST API describes them and converted back, every node and key comes back, and the normalizer output and all 134 extractor columns are identical to the plugin's.",
        "30 live frames (7,641 nodes) fetched again through the REST API and compared with their plugin-saved copies: no node or key difference.",
      ],
      note: "Only variable-font axes and the letter-spacing unit label differ, because the REST API does not send them. `python -m figma_rest compare` repeats the check on your own frames.",
    },
    {
      id: "chart-audit",
      name: "Chart-type audit",
      result: "53 of 69 chart components · 25 designs",
      detail: [
        "An audit of 69 chart components across 25 designs found 53 right. The confidence cut-off below which a chart label is not trusted was set from it (8 of the 9 components below 0.5 were wrong).",
      ],
      note: "Recorded 6 October 2026. It should be re-run after any change to the classifier or the generator.",
    },
    {
      id: "ml-recall",
      name: "Model recall on held-out kits",
      result: "kpi_card 74% · chart 85% · table 77%",
      detail: [
        "On the 72 saved designs, one kit held out at a time (Design, Dashboard, Health): kpi_card 171 of 230, chart 109 of 128, table 58 of 75. 21, 33 and 8 components matched no reference widget.",
      ],
      note: "From `python -m ml.walk evaluate`, as recorded in the README; not re-run for this page. The reference is Jev's labels after cleaning, matched by box (IoU 0.7 or more), not hand-measured boxes.",
    },
  ] as Measurement[],
  notMeasuredTitle: "Not measured yet",
  notMeasured: [
    "Layout fidelity: how closely the tiles match the source design",
    "page.json quality on unseen designs",
    "Time per design",
    "Cost per design",
    "Consistency between fresh classifier runs",
    "Human edits needed before a page is usable",
  ],
  notMeasuredLabel: "Not measured yet",
};

export const closing = {
  title: "Where it stands",
  body: "A pipeline that runs end to end and is plain about its gaps. Read the technical detail, the known limits, or see how to run it.",
};

export const technicality = {
  title: "Technicality",
  intro: "A reference for each stage, the stack, and the settings the backend reads.",
  model: "Jev (TypeSafe AI)",
  // The 22 labels the classifier supports (backend/classifier.py).
  labels: [
    "kpi_card", "kpi_strip", "line_chart", "bar_chart", "table", "ranked_list", "sidebar_nav", "donut_chart", "header",
    "progress_widget", "activity_feed", "task_list", "calendar", "map", "profile_card", "quick_actions", "promo_card",
    "filter_bar", "search_bar", "pagination", "badge", "other",
  ],
  structures: [
    { name: "single_widget", body: "The node is one widget; its children are not looked at." },
    { name: "layout_container", body: "The node holds several widgets; its children are inspected." },
    { name: "widget_part", body: "The node is a piece of a widget, not a widget on its own." },
  ],
  sections: [
    {
      id: "plugin", title: "Figma plugin and Figma link import",
      body: [
        "The plugin (TypeScript, built with esbuild) reads the selected frame and saves its full layer tree to Supabase: names, types, geometry, fills, text and nesting.",
        "A pasted Figma link does the same through the Figma REST API. The backend fetches the frame, converts it to the plugin's JSON and saves it with the same columns. A repeated import of the same frame with identical content adds no row.",
      ],
    },
    {
      id: "normalizer", title: "Normalizer and regroup",
      body: [
        "The normalizer is plain code. It walks the layer tree and gives every node its position, size, auto-layout (mode, padding, spacing) and style (fills, strokes, opacity, corner radius). The text of each subtree is bubbled up to every ancestor, de-duplicated.",
        "Regroup runs before classification, only on mostly flat frames: a frame whose first multi-child node has at least 8 children, at least 30% of them bare leaves. It wraps each large filled rectangle and the siblings inside it into one synthetic frame. The thresholds are uncalibrated.",
      ],
    },
    {
      id: "classifier", title: "Jev classifier",
      body: [
        "Jev decides which nodes are components. The classifier walks the tree from the root and makes one Jev call per node. A node is committed as one component, or opened up, depending on its answers and on a look-ahead: a container is split only when it has at least two widget-like children.",
        "Each call answers two questions: one of the 22 labels, and one of three structures (below). Each component gets a confidence score. Page chrome that Jev labels with high confidence, such as a header or sidebar, is kept whole.",
        "A table drawn as a stack of touching strips with the same left and right edge stays one component. That rule is uncalibrated.",
        "Results are cached per design and stamped with a classifier version and a hash of the label definitions, so an old cache is recomputed on the next classify.",
      ],
    },
    {
      id: "ml", title: "ML model",
      body: [
        "Jev's split decides which nodes are components; a trained model can rename them. The model has four classes: kpi_card, chart, table and other. It was trained on 1,224 labelled components from 72 designs (the 1,254 rows of the cleaned dataset, less 30 rows with duplicate features), with an extractor that measures about 120 numeric features per component.",
        "Four classes cannot name a chart's type or page chrome, so the labels are combined, not replaced. If the model says chart, Jev's chart type is kept when it named one. If it says kpi_card or table, that label wins. If it says other, Jev's finer label (header, sidebar_nav, filter_bar, pagination, ranked_list, kpi_strip) is kept; if Jev had said kpi_card, table or a chart, the part is marked other for review.",
        "Jev's container decision is then made again. When Jev cut a table into one widget per row and the model calls each row other, fewer than two widgets remain, so the container becomes one table again.",
        "On the 72 training designs, generated widgets went from 885 to 736 and table widgets from 188 to 69, all pages still valid. The model was trained on these designs, so this shows the wiring works, not accuracy. Accuracy on held-out kits is under Limits.",
        "The backend is chosen with CLASSIFIER_BACKEND: auto (the default: Jev's components, the model's labels once a model file exists), jev, jev_ml, ml (the rule-based extractor and the model, without Jev) or labels.",
      ],
    },
    {
      id: "generator", title: "Generator",
      body: [
        "The generator is plain code. It cuts the page along whitespace gaps (bands first, then columns) and splits each region's 12 columns and rows by pixel size. Tiles come out in flow order.",
        "It builds one widget per component from one template per label family: text panels, line, column and bar charts, doughnut charts, tables, label and bar pairs, and image placeholders. Text, fonts and colours come from the design. Chart values are read where the design contains them.",
        "Chart geometry is checked against the label: regularly spaced equal-width shapes on a shared baseline are bars; a wide continuous vector is a line. A chart label with confidence below 0.5 and no clear bars or line becomes a text panel that keeps all its text.",
        "By default page chrome (sidebar, filter bar, search bar, pagination) is left out and the content reflows to 12 columns.",
      ],
    },
    {
      id: "validation", title: "Validation",
      body: ["Every page is checked against the format rules before it is written: tile bounds, overlaps, required widget fields and allowed widget types. The page carries only Vista keys."],
    },
    {
      id: "report", title: "Review report",
      body: [
        "Everything the system had to guess is listed, in two groups. Items that need attention change a design's status in the app. Info items are worth a look but do not.",
        "Some caveats are about Vista, not about a design, for example template types that Vista has not rendered. They are shown once, not counted per design.",
      ],
    },
    {
      id: "stack", title: "Stack",
      body: [],
    },
    {
      id: "settings", title: "Settings",
      body: ["The backend reads these from a .env file. Only the names are shown here; keep the values out of version control and out of the front end."],
    },
  ],
  reportCategories: [
    { name: "Rejected legends / bad categories", group: "attention" },
    { name: "Label / geometry overrides and low label confidence", group: "attention" },
    { name: "One widget covers most of the page", group: "attention" },
    { name: "Likely invisible text (contrast below 1.5)", group: "attention" },
    { name: "Text without a fill", group: "attention" },
    { name: "Frame is mostly flat", group: "attention" },
    { name: "Validation errors", group: "attention" },
    { name: "Low-contrast text (1.5 to 3)", group: "info" },
    { name: "Page chrome left out", group: "info" },
    { name: "Chart label too weak: kept as text", group: "info" },
    { name: "Components outside the page frame", group: "info" },
    { name: "Unplaced parts", group: "info" },
  ] as const,
  stack: [
    { layer: "Backend", tech: "Python 3.11 · FastAPI · Uvicorn" },
    { layer: "Database", tech: "Supabase (PostgreSQL)" },
    { layer: "Classification", tech: "Jev, through TypeSafe AI" },
    { layer: "Model", tech: "scikit-learn, with numpy, pandas and joblib" },
    { layer: "Figma plugin", tech: "TypeScript, built with esbuild" },
    { layer: "Figma link import", tech: "Figma REST API" },
    { layer: "Front end", tech: "React 19 · TypeScript · Vite" },
  ],
  env: [
    { name: "SUPABASE_URL", body: "Your Supabase project's address." },
    { name: "SUPABASE_KEY", body: "The key the backend uses to read and write designs." },
    { name: "JEV_API_KEY", body: "For Jev classification. Not needed when a design already has a valid cached result." },
    { name: "FIGMA_TOKEN", body: "A Figma personal access token (File content: read). Only for importing from a Figma link." },
  ],
  envOptional: "Optional: CLASSIFIER_BACKEND chooses where components and labels come from, and SUPABASE_TABLE names the table (default designs).",
  sampleLabel: "An invented page.json, trimmed",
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
        "value": "1,204"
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
  sampleNote: "Illustrative only. It shows the shape of a tile, not the exact keys of a real page.",
};

export const limits = {
  title: "Limits and next steps",
  intro: "What works, what does not yet, and what comes next.",
  worksTitle: "What works",
  notYetTitle: "What does not work yet",
  knownTitle: "Known limits",
  items: [
    { name: "No Vista runtime to check against", body: "The output follows the format guide and one sample page. Nothing has been rendered by Vista." },
    { name: "Table and image templates are unverified", body: "Both are produced, but they have not been checked against Vista." },
    { name: "Some chart details are unverified", body: "The label and bar pair, chart colours (paletteColors), annotation offsets and chip margins have not been checked against Vista." },
    { name: "Line and area values are placeholders", body: "Only their bounding boxes are in the design, so their values are deterministic placeholders. Bar and donut values are read from the design where it contains them; charts with nothing readable stay at 0." },
    { name: "Four widget types are not built", body: "msColumn2d, msLine and msCombi2d are not built. A pie chart is drawn as a donut, because pie2d is not built. Comment widgets are replaced by annotation text." },
    { name: "The sidebar is left out by default", body: "Content reflows to 12 columns. Top bars and headers stay. Turn on “Include page chrome” to keep the sidebar." },
    { name: "Flat-frame regrouping is uncalibrated", body: "Its thresholds were written down after looking at two flat designs and were not tested on others. Grouping is by position only, so decorative shapes and charts drawn as bare vectors can still come out wrong." },
    { name: "Classifier output varies between fresh runs", body: "The same design can produce different labels, widgets and review flags. Results are cached per design, so repeated generates are stable until the design changes or you re-classify." },
  ],
  next: [
    "Score page.json quality on unseen designs",
    "Check the templates and chart details against a Vista runtime",
    "Read real series values for line and area charts",
    "Build the missing widget types",
    "Calibrate the regroup and grid thresholds on more designs",
  ],
};

export const about = {
  title: "About",
  intro: "Vista POC turns a Figma dashboard design into the page format Vista uses, and says what it had to guess.",
  problemTitle: "The problem",
  pipelineTitle: "How it works, in plain terms",
  pipelineIntro: "Eight steps, from a Figma frame to a checked page. Only the classification steps use a model; the rest is ordinary code.",
  appTitle: "What the app does",
  appFeatures: [
    { name: "Designs", body: "A list of saved designs with a status (not generated, generated, needs attention, failed), tile count, last run and a small map of each page's tiles. Search, sort and select several at once." },
    { name: "Add a design", body: "Paste a Figma link to a frame, or a link to a file and pick from its frames. Or paste the JSON the plugin saved." },
    { name: "Normalize, classify, generate", body: "Run each step on one design or on a selection, and view the JSON each step returned. Copy or download it." },
    { name: "Workspace", body: "The source components next to the generated 12 × 12 tiles. Select a tile to see its widget JSON and its review notes." },
    { name: "Review report", body: "What needs attention and what is only worth a look, with a path to the tile or component it is about." },
    { name: "Packaging", body: "Download pages as a zip laid out for the Vista static API, with a subject area, topic and slide id for each." },
    { name: "Score all", body: "Generate every saved design in turn and read back widgets, tiles, flags, errors and time." },
    { name: "Status", body: "Whether the backend and Supabase answer, and whether a Jev key is set." },
  ],
  teamTitle: "Team",
  team: ["Kaki Maneesh", "Momula Harinath Reddy", "Rameneni Manikanta"],
  runTitle: "Run it locally",
  runIntro: "Vista POC runs on your own machine. It is not deployed: the backend holds your Supabase, Jev and Figma keys, reads real designs, and has no login.",
  runSteps: [
    {
      title: "Install the backend",
      code: "pip install -r backend/requirements.txt",
      note: "Python 3.11.",
    },
    {
      title: "Add your settings",
      code: "SUPABASE_URL=\nSUPABASE_KEY=\nJEV_API_KEY=\nFIGMA_TOKEN=",
      note: "Put these in backend/.env. The file is git-ignored. Create the designs table in Supabase with the SQL in supabase/schema.sql.",
    },
    {
      title: "Build the front end",
      code: "cd frontend\nnpm install\nnpm run build",
      note: "This builds the app and this site into frontend/dist.",
    },
    {
      title: "Start the backend",
      code: "cd backend\npython -m uvicorn main:app --port 8000",
      note: "Open http://127.0.0.1:8000/app for the app. This site is at http://127.0.0.1:8000/.",
    },
    {
      title: "Optional: build the Figma plugin",
      code: "cd \"figma-plugin/figma report generator\"\nnpm install\nnpm run build",
      note: "Add your Supabase URL and key to config.local.ts, then in Figma choose Plugins, Development, Import plugin from manifest and pick manifest.json.",
    },
  ],
  runWarning: "There is no login. Run it only on your own machine.",
};
