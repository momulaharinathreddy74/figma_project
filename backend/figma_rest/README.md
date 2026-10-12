# figma_rest: import a design from the Figma REST API

Paste the link of a Figma frame and get the same design row the Figma plugin would have saved. The plugin stays; both
ways give the same JSON, so normalize, Jev, the model and the generator cannot tell them apart.

```
Figma link ──► url.py ──► client.py ──► convert.py ──► importer.py ──► Supabase row
 (?node-id=…)  file key,   GET /v1/files   REST node →   name, figma_node_id, file_name,
               node id     /:key/nodes     plugin JSON   page_name, extracted_at, raw_json
```

| File | What it does |
|---|---|
| `url.py` | A figma.com link → (file key, node id). `/design/`, `/file/`, `/proto/`, `/board/`, branch links; `node-id=1-2` → `1:2`. |
| `client.py` | The requests to `api.figma.com` (token in the `X-Figma-Token` header, 60 s timeout, errors mapped: 403 token refused, 404 not found, 429 rate limit), a node's subtree, a file's pages and top-level frames. |
| `convert.py` | `to_plugin_json()`: a REST node → exactly what the plugin's `extractNode()` writes. |
| `importer.py` | `import_from_url()`: link → `{record, source}`; `build_record()` makes the row the plugin inserts. Nothing is saved here. |
| `compare.py` | `diff_designs()`: node-by-node diff of a REST import and a plugin-saved copy. |
| `cli.py` | `python -m figma_rest frames <link>` and `compare <link>`. |
| `tests/` | pytest suites, no network. `rest_model.py` models how REST describes a node, for round-trip tests. |

The backend uses it through three endpoints in `backend/main.py`: `GET /figma/status`, `POST /figma/frames`,
`POST /figma/import` (see the repository README, "Step 1b" and "API Endpoints"). The front end's part is in
`frontend/src/figma/`: the link check, the hook and the form on the Add design screen.

## Setup

Create a personal access token in Figma (Settings > Security > Personal access tokens, scope **File content: read**) and put
it in `.env` as `FIGMA_TOKEN`, then restart the backend. The token is only sent to `api.figma.com`; it is never returned or
logged, and `GET /figma/status` reports only whether it is set. Do not paste it into chats or commits.

## Same format as the plugin

The REST API describes a node differently from the plugin: defaults left out (`visible`, `opacity`, `layoutMode`, padding ...),
RGBA colours, the font settings in a `style` object, `cornerRadius` next to `rectangleCornerRadii`. `to_plugin_json()` writes the
plugin's keys, per node type, with these rules:

- `x`, `y`, `width`, `height` and `absoluteBoundingBox` are absolute, as in the plugin; a node REST gives no bounds for gets the keys at its parent's origin with size 0.
- Paints are `{type, visible, opacity, color {r,g,b} | gradientStops | scaleMode}`; REST's colour alpha is multiplied into `opacity`.
- Auto-layout keys (`layoutMode`, alignments, padding, `itemSpacing`) only on frame-like nodes, with their defaults written out; `clipsContent` likewise; `isMask`, `opacity`, `blendMode`, `visible` and `effects` on every node.
- `fills`, `strokes`, `strokeWeight` on shapes and text; `cornerRadius` where the plugin has it. Corners with different radii and sides with different stroke weights are "mixed" in the plugin, so the key is left out.
- Text: `characters`, `fontSize`, `fontName {family, style}` (style from REST's `fontStyle`), `fontWeight`, `lineHeight {unit, value}`, `letterSpacing {unit, value}`, alignments, `textDecoration`, `textCase`; a value that differs between characters (`characterStyleOverrides`) is `"mixed"`.
- `REGULAR_POLYGON` is `POLYGON`; the depth limit is the plugin's 50 levels (`_truncated`).

What REST cannot give is not invented: variable-font axes (`fontName.variationSettings`), a letter-spacing set in the "raw" unit, and a stroke
width of 0 on nodes without a stroke. None of them is read by the pipeline.

## How it was checked

- Against Figma's published REST API types (`figma/rest-api-spec`): property names, value sets, which values are optional.
- On 72 saved designs (22,184 nodes), rewritten the way REST describes them and converted back: every node and key returns, and
  the normalizer output and all 134 extractor columns are identical to the plugin's. (`tests/test_roundtrip.py` does this on the
  committed fixtures.)
- **On live responses.** All 30 frames saved with the plugin from one file (7,641 nodes) were fetched again through the REST API
  with a real token and compared node by node, by node id: no node missing or extra, no key that only one side has, and identical
  normalizer output and extractor rows (every column) for all 30. (A separate 228-node frame was also compared with a plugin copy
  from another file, matched by position in the tree: the same result, up to 1e-7 of float noise from the canvas offsets.) Two value differences remain, both limits of the REST API: the plugin's `fontName.variationSettings` (variable-font
  axes, 2,495 text nodes) is not in REST, and a letter-spacing set in Figma's "raw" unit is not sent by REST at all (10 text nodes in
  4 frames), so it comes out as 0%. Two differences found by these comparisons were fixed: the plugin spells out a shadow's `spread`
  and `boundVariables`, and the `boundVariables` of each gradient stop.
- To repeat it on your own frames: save a frame with the plugin, then run
  `python -m figma_rest compare "<link to the same frame>"` from `backend/` (same file name and node id). It diffs the REST import
  with the plugin's saved row and lists every key or value that differs.

## Tests

```
cd backend
python -m pytest figma_rest -q        # this package (also: pytest figma_rest)
python -m pytest -q                   # everything
```
