# Changelog

## 0.4.1

The graph.yaml format is unchanged.

### Added
- The OpenSpec reader and roadmap record a change's `security.md`, `verify.md` and `review.md` when present.

## 0.4.0

The graph.yaml format is unchanged.

### Added
- `zinet.openspec.reader`: an OpenSpec root's specs and changes (explore, proposal, design, tasks, spec deltas) as plain data.
- `zinet.openspec.roadmap`: milestones from `openspec/milestones.yaml`, progress, a roadmap as a graph.yaml graph, and `load_roadmap` for display. See `docs/GUIDE/openspec-roadmap.md`.

## 0.3.0

Loading and validation now agree with `docs/SPECIFICATION.md`. Several changes affect callers of `load_graph`.

### Changed
- **A duplicate id inside one file no longer makes `load_graph` raise.** `validate` reports it as `duplicate_id` (`zinet validate` exits 1 instead of 2). An id defined in two *different* files is still a load error, and the message now names the file that really defines each copy. Callers that relied on `load_graph` raising for duplicate ids must call `validate`. `slice_to`, `diff_graphs` and `Graph.index()` still raise `ValueError` on duplicates.
- **A file reached through several import paths is merged once** (`A` imports `B` and `C`, both import `D`): it used to fail with a duplicate id error.
- `version: 1.0` written without quotes is accepted as `"1.0"`; a layer or `imports` key with no value (a bare `primitives:`) is an empty list.
- A top-level value that is not a mapping (`[]`, `0`, `''`) is now rejected; only an empty or comment-only file is an empty graph.
- Dumping a graph (`dump_graph`, `to_yaml`, so also `zinet prettify` and `zinet slice`) keeps YAML-native `meta` values such as dates; they used to be turned into strings, so load, dump, load gave an unequal graph.
- Load errors name the file and the field but no longer repeat values taken from the file.

### Added
- `validate` warns with `duplicate_dep` when a node lists the same dependency more than once (a warning, so no graph becomes invalid).
- `zinet.io.yaml_error_text`.

### Fixed
- Malformed YAML exits 2 with one error line (file, line, column) instead of a traceback, in every command including `prettify` and `convert`.
- A duplicated id's `orphan` warning is reported once, and a cycle through a duplicated id's copies is still found.
- `docs/SPECIFICATION.md`: applications may depend on primitives and concepts (not on other applications), matching rule V4; the new load rules are written down. `CLAUDE.md` names the optional checks `reducible` / `connected`.

## 0.2.3

- `zinet.click_helpers` (`click` is now a core dependency): `FullHelpGroup`, a `click.Group` that never truncates command summaries with "..." in `--help` (subgroups inherit it), `HELP_OPTION_NAMES` for `-h`/`--help`, and `version_option(package, prog_name)` for `-v`/`--version` (reads the installed distribution's version).

## 0.2.2

- `Style.default_layout` (the arrangement the interactive page starts on) is now in the published package; 0.2.1 on PyPI was built before it, so GraphLang's `graf vis` failed with it.

## 0.2.1

- `Style.show_kind` (default `True`): set it to `False` and nodes show only their label, in the interactive page, graphviz, mermaid and pyvis; the colour and the legend still say the kind.
- Node text in the interactive page wraps inside the box (long labels no longer overflow).
- Tests: the page's JavaScript is checked with `node` and its behaviour in headless Chrome (skipped when either is missing).

## 0.2.0

Additive: the public API of 0.1.0 (`load_graph`, `validate`, `diff_graphs`, `slice_to`, `dump_graph`, `render`) is unchanged.

### Added
- **Graph algorithms** on a plain `networkx.DiGraph` (`zinet.algorithms`): `to_networkx`, `is_acyclic`, `ensure_acyclic`, `restrict`, `applications_of`, `build_order`, `learning_path`, `gap`, `productivity_order`, `reducible`, `mandatory_subgraph`. Options reproduce the copies in graph-code and ConceptBook. `topological_order` and `ancestors` also accept a `DiGraph`. New `UnknownNodeError` (a `KeyError`).
- **Optional validator checks** `not_reducible` and `disconnected` (`validate(checks=...)`, `zinet validate --check NAME` / `--strict`), off by default.
- **`zinet.vis`**: draw and trim any `networkx` graph. Engines cytoscape (interactive HTML, works offline, Cytoscape.js bundled), graphviz, mermaid, ascii in the core install; pyvis and graphify as extras (`zinet[pyvis]`, `zinet[graphify]`). `Style`, `select`. The page shows data edges on demand, highlights a node's connections, and collapses groups.
- **`zinet render --format html|ascii`.**
- **Comment-preserving YAML** (`zinet.roundtrip`): `zinet prettify --write` keeps comments; `zinet convert` goes between YAML and JSON, keeping comments in a small SQLite database (`~/.zinet/comments.db`, `$ZINET_HOME`, `--store`).
- **`zinet.formats`**: a GraphLang workflow or a ConceptBook / graph-code graph is reported as such, with the command to use, instead of a schema error.

### Changed
- `prettify --write` no longer refuses files with comments; it refuses only if a comment cannot be put back exactly.

### Notes
- Core dependencies are unchanged (networkx, pydantic, pyyaml). The wheel now includes `src/zinet/vis/data/cytoscape.min.js` (Cytoscape.js 3.30.2, MIT) with its license.
