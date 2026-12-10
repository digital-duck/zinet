"""Load, resolve, and dump graph.yaml files."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError
from pydantic_core import to_jsonable_python

from .formats import explain_foreign
from .schema import Graph, Layer


def load_graph(path: str | Path, resolve_imports: bool = True) -> Graph:
    """Load a graph.yaml. With `resolve_imports`, merge every file listed under `imports:`.

    Import paths are relative to the importing file. Imported nodes keep their ids (no
    namespacing); a duplicate id across files is an error. The returned graph has no `imports`.
    This does not run `validate`; call that separately for structural checks.
    """
    source = Path(path)
    graph = _read(source)
    if resolve_imports:
        graph = _resolve(graph, source, stack=())
    return graph


class _IndentedDumper(yaml.SafeDumper):
    """Indents list items under their parent key ("  - id: a") instead of PyYAML's flush style."""

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        return super().increase_indent(flow, False)


def _yaml_native(value: Any) -> Any:
    """`meta` as YAML can store it: dates stay dates, containers become lists/dicts, anything else becomes its JSON form."""
    if isinstance(value, (datetime.date, datetime.datetime)):  # datetime is a date
        return value
    if isinstance(value, dict):
        return {key: _yaml_native(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_yaml_native(item) for item in value]
    return to_jsonable_python(value)


def to_yaml(graph: Graph) -> str:
    data = graph.model_dump(mode="json", exclude_defaults=True)
    for layer in Layer:  # JSON mode turns dates into strings; put `meta` back with its dates intact
        for dumped, node in zip(data.get(layer.value, []), getattr(graph, layer.value)):
            if node.meta:
                dumped["meta"] = _yaml_native(node.meta)
    data = {"version": graph.version, **data}  # always written, first, even when default
    return yaml.dump(data, Dumper=_IndentedDumper, sort_keys=False, allow_unicode=True)


def dump_graph(graph: Graph, path: str | Path) -> None:
    Path(path).write_text(to_yaml(graph), encoding="utf-8")


SUPPORTED_VERSIONS = ("1.0",)


def yaml_error_text(exc: yaml.YAMLError) -> str:
    """Where and why YAML failed to parse, without quoting any of the source text."""
    mark = getattr(exc, "problem_mark", None)
    problem = getattr(exc, "problem", None) or "could not be parsed"
    where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark is not None else ""
    return f"invalid YAML{where}: {problem}"


def _describe(exc: ValidationError) -> str:
    """Pydantic's findings as field path + reason, never the offending input values."""
    errors = exc.errors(include_input=False, include_url=False, include_context=False)
    lines = [f"{'.'.join(str(part) for part in err['loc']) or '(document)'}: {err['msg']}" for err in errors]
    return f"{len(lines)} validation error(s): " + "; ".join(lines)


def _normalise(data: dict) -> dict:
    """Accept common YAML spellings: a numeric `version`, and a layer or `imports` key left empty (null)."""
    data = dict(data)
    if isinstance(data.get("version"), (int, float)) and not isinstance(data["version"], bool):
        data["version"] = str(data["version"])
    for key in ("imports", *(layer.value for layer in Layer)):
        if key in data and data[key] is None:
            data[key] = []
    return data


def _read(path: Path) -> Graph:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"{path}: {yaml_error_text(exc)}") from None
    if data is None:  # an empty file, or one holding only comments
        data = {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: top level must be a mapping")
    foreign = explain_foreign(data)
    if foreign:
        raise ValueError(f"{path}: {foreign}")
    data = _normalise(data)
    if str(data.get("version", "1.0")) not in SUPPORTED_VERSIONS:
        raise ValueError(f"{path}: unsupported graph version {data['version']!r}; supported: {', '.join(SUPPORTED_VERSIONS)}")
    try:
        return Graph.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"{path}: {_describe(exc)}") from None


class _Merge:
    """State of one `load_graph` call: the merged layers, where each id came from, and the files already merged."""

    def __init__(self) -> None:
        self.layers: dict[Layer, list] = {layer: [] for layer in Layer}
        self.origin: dict[str, Path] = {}  # node id -> the file that defines it
        self.files: set[Path] = set()  # resolved paths already merged

    def add(self, layer: Layer, node, where: Path) -> None:
        # Two files defining one id is a load error. The same id twice inside one file is left for `validate` (duplicate_id).
        first = self.origin.setdefault(node.id, where)
        if first.resolve() != where.resolve():
            raise ValueError(f"duplicate node id {node.id!r}: defined in {first} and {where}")
        self.layers[layer].append(node)


def _resolve(graph: Graph, source: Path, stack: tuple[Path, ...]) -> Graph:
    merge = _Merge()
    _merge_into(merge, graph, source, stack)
    return Graph(
        version=graph.version,
        primitives=merge.layers[Layer.PRIMITIVES],
        concepts=merge.layers[Layer.CONCEPTS],
        applications=merge.layers[Layer.APPLICATIONS],
    )


def _merge_into(merge: _Merge, graph: Graph, source: Path, stack: tuple[Path, ...]) -> None:
    key = source.resolve()
    if key in stack:
        chain = " -> ".join(str(p) for p in (*stack, key))
        raise ValueError(f"import cycle: {chain}")
    merge.files.add(key)

    here = (*stack, key)
    for imp in graph.imports:
        child_path = source.parent / imp
        # A file already merged through another path (a diamond) is skipped; one still being merged is a cycle.
        if child_path.resolve() in merge.files and child_path.resolve() not in here:
            continue
        _merge_into(merge, _read(child_path), child_path, here)
    for layer, node in graph.layered_nodes():
        merge.add(layer, node, source)
