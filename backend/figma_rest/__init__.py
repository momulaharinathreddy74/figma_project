"""Import a design from the Figma REST API, in the same JSON the Figma plugin saves.

    python -m figma_rest frames <figma url>                  # the frames of a file (to pick a node-id)
    python -m figma_rest compare <figma url> [--row ID]      # REST import vs the plugin-saved copy of the same frame

The plugin (figma-plugin/figma report generator/code.ts) walks the selected node and writes a tree of nodes with a fixed
set of keys; the REST API describes the same node differently (defaults left out, RGBA colours, the font settings in a
`style` object, `visible` and `opacity` missing when they have their default value).  to_plugin_json() turns a REST node
into exactly the plugin's shape, so everything after it (normalizer, extractor, classifier, generator) sees the same data
whichever way a design arrived.  The node ids are the same in both (the plugin and the REST API use Figma's own ids,
instance children included).

Setup: a Figma personal access token (Figma > Settings > Security > Personal access tokens, scope "File content:
read") in .env as FIGMA_TOKEN.  The token is only sent to api.figma.com, in the X-Figma-Token header.

Layout of this package:
    url.py        a Figma link -> (file key, node id)
    client.py     the REST requests (token, node, pages, frames)
    convert.py    a REST node -> the plugin's JSON
    importer.py   link -> the row the plugin would have saved
    compare.py    diff of a REST import and a plugin-saved copy
    cli.py        python -m figma_rest frames|compare
    tests/        pytest suites (no network)
"""
from .client import (API, FRAME_TYPES, TIMEOUT_S, fetch_node, fetch_pages, list_frames, page_name_of,  # noqa: F401
                     token_from_env)
from .compare import diff_designs, format_diff  # noqa: F401
from .convert import MAX_DEPTH, count_nodes, to_plugin_json  # noqa: F401
from .errors import FigmaError  # noqa: F401
from .importer import build_record, import_from_url  # noqa: F401
from .url import normalize_node_id, parse_figma_url  # noqa: F401
