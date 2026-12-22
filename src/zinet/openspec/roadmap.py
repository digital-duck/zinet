"""Milestones and progress over OpenSpec artifacts, expressed as a graph.yaml graph.

OpenSpec has no milestones, so they come from a hand-written `openspec/milestones.yaml`:

    milestones:
      - id: mvp-1
        goal: A human can review every checkpoint     # optional
        target: 2026-12-31                            # optional
        must:     [add-checkpoint-engine, {change: add-review-console, size: M}]
        optional: [{change: add-graph-view, size: L}]

The graph: documents are primitives, changes and specs are concepts, milestones are applications. A node depends on what it is
made of: a change on its documents, a spec on the changes touching it, a milestone on its changes. Everything else is in `meta`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..io import load_graph, to_yaml, yaml_error_text
from ..schema import Graph, Node
from .reader import Change, read_openspec, repo_of_change

SIZES = ("S", "M", "L")
PLAN_FILE = "milestones.yaml"


class RoadmapError(ValueError):
    """The roadmap cannot be built or read; the message says why."""


@dataclass(frozen=True)
class Item:
    change: str
    size: str | None = None


@dataclass(frozen=True)
class Milestone:
    id: str
    goal: str | None = None
    target: str | None = None
    must: list[Item] = field(default_factory=list)
    optional: list[Item] = field(default_factory=list)


@dataclass(frozen=True)
class Roadmap:
    graph: Graph
    warnings: list[str]


def _check_keys(mapping: dict, allowed: tuple[str, ...], where: str) -> None:
    unknown = sorted(str(key) for key in set(mapping) - set(allowed))
    if unknown:
        raise RoadmapError(f"{where}: unknown key(s) {', '.join(unknown)}; expected {', '.join(allowed)}")


def _item(raw, where: str) -> Item:
    if isinstance(raw, str) and raw.strip():
        return Item(raw.strip())
    if not isinstance(raw, dict):
        raise RoadmapError(f"{where}: an item is a change name or {{change: name, size: S|M|L}}")
    _check_keys(raw, ("change", "size"), where)
    name, size = raw.get("change"), raw.get("size")
    if not isinstance(name, str) or not name.strip():
        raise RoadmapError(f"{where}: an item needs a `change` name")
    if size is not None and size not in SIZES:
        raise RoadmapError(f"{where}: size of {name!r} must be one of {', '.join(SIZES)}")
    return Item(name.strip(), size)


def read_milestones(root: str | Path) -> list[Milestone]:
    """The plan in `<root>/openspec/milestones.yaml`, in file order; [] when there is none. The file is only read."""
    file = Path(root) / "openspec" / PLAN_FILE
    if not file.is_file():
        return []
    try:
        data = yaml.safe_load(file.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise RoadmapError(f"{PLAN_FILE}: {yaml_error_text(e)}") from e
    except (OSError, UnicodeDecodeError, ValueError) as e:  # ValueError: an impossible date such as 2026-13-01
        raise RoadmapError(f"{PLAN_FILE}: cannot read ({e})") from e
    if data is None:
        return []
    if not isinstance(data, dict):
        raise RoadmapError(f"{PLAN_FILE}: the top level must be a mapping with a `milestones` list")
    _check_keys(data, ("milestones",), PLAN_FILE)
    entries = data.get("milestones") or []
    if not isinstance(data.get("milestones", []), (list, type(None))):
        raise RoadmapError(f"{PLAN_FILE}: `milestones` must be a list")

    milestones: list[Milestone] = []
    for number, raw in enumerate(entries, 1):
        where = f"{PLAN_FILE}: milestone {number}"
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"].strip():
            raise RoadmapError(f"{where} needs a text `id`")
        _check_keys(raw, ("id", "goal", "target", "must", "optional"), where)
        if any(m.id == raw["id"] for m in milestones):
            raise RoadmapError(f"{PLAN_FILE}: repeated milestone id {raw['id']!r}")
        lists = {}
        for key in ("must", "optional"):
            values = raw.get(key) or []
            if not isinstance(values, list):
                raise RoadmapError(f"{where}: `{key}` must be a list")
            lists[key] = [_item(value, where) for value in values]
        goal, target = raw.get("goal"), raw.get("target")
        milestones.append(Milestone(raw["id"], None if goal is None else str(goal), None if target is None else str(target), **lists))
    return milestones


def _named(changes: list[Change]) -> dict[str, Change]:
    """name -> change. A shared name goes to the active change, else the newest archive; the others keep their folder name."""
    best_first = sorted(changes, key=lambda c: (not c.archived, c.folder), reverse=True)
    named: dict[str, Change] = {}
    for change in best_first:
        named[change.folder if change.name in named else change.name] = change
    return named


def _resolve(item: str, named: dict[str, Change]) -> str:
    """The change an item means: that name, else the one `<repo>__<item>`, else the item itself (planned)."""
    if item in named:
        return item
    legacy = sorted(n for n in named if repo_of_change(n) and n.rsplit("__", 1)[1] == item)
    if len(legacy) > 1:
        raise RoadmapError(f"{PLAN_FILE}: {item!r} could be any of {', '.join(legacy)}; use the full name")
    return legacy[0] if legacy else item


def _state(change: Change) -> str:
    if change.archived:
        return "archived"
    return "complete" if change.tasks_total and change.tasks_done == change.tasks_total else "active"


def _progress(sections: dict[str, list[tuple[str, str | None]]], named: dict[str, Change]) -> dict:
    progress: dict = {}
    remaining: dict = {}
    for key, items in sections.items():
        done = 0
        left = dict.fromkeys((*SIZES, "unsized"), 0)
        for name, size in items:
            if name in named and named[name].archived:
                done += 1
            else:
                left[size or "unsized"] += 1
        progress[f"{key}_done"], progress[f"{key}_total"] = done, len(items)
        remaining[key] = left
    return {**progress, "remaining": remaining}


def _meta(**values) -> dict:
    return {key: value for key, value in values.items() if value is not None}


def build_roadmap(root: str | Path) -> Roadmap:
    """The roadmap of the OpenSpec root `root` (the folder holding `openspec/`)."""
    root = Path(root)
    if not (root / "openspec").is_dir():
        raise RoadmapError(f"{root}: no openspec/ folder")
    spec = read_openspec(root)
    named = _named(spec.changes)

    documents: list[Node] = []
    change_deps: dict[str, list[str]] = {}
    for name, change in named.items():
        entries = [(kind, kind, doc.path) for kind, doc in change.documents.items()]
        entries += [(f"specs/{d.capability}", "delta", d.path) for d in change.deltas]
        change_deps[name] = [f"doc:{name}/{part}" for part, _, _ in entries]
        documents += [Node(id=f"doc:{name}/{part}", meta={"kind": kind, "path": path}) for part, kind, path in entries]

    applications: list[Node] = []
    placed: dict[str, str] = {}  # change name -> milestone id
    for milestone in read_milestones(root):
        sections: dict[str, list[tuple[str, str | None]]] = {}
        for key in ("must", "optional"):
            sections[key] = []
            for item in getattr(milestone, key):
                name = _resolve(item.change, named)
                if name in placed:
                    raise RoadmapError(f"{PLAN_FILE}: {item.change!r} is listed more than once")
                placed[name] = milestone.id
                sections[key].append((name, item.size))
        applications.append(Node(
            id=f"milestone:{milestone.id}",
            label=milestone.id,
            deps=[f"change:{name}" for items in sections.values() for name, _ in items],
            meta=_meta(
                kind="milestone", goal=milestone.goal, target=milestone.target,
                **{key: [_meta(change=name, size=size) for name, size in items] for key, items in sections.items()},
                progress=_progress(sections, named),
            ),
        ))

    concepts: list[Node] = []
    for name in sorted({*named, *placed}):
        change = named.get(name)
        if change is None:
            meta = _meta(kind="change", state="planned", milestone=placed[name])
        else:
            meta = _meta(
                kind="change", state=_state(change), path=change.path, archived_on=change.archived_on,
                tasks={"done": change.tasks_done, "total": change.tasks_total}, milestone=placed.get(name),
            )
        concepts.append(Node(id=f"change:{name}", label=name, deps=change_deps.get(name, []), meta=meta))

    published = {s.capability: s.path for s in spec.specs}
    touching: dict[str, list[str]] = {}
    for name in sorted(named):
        for delta in named[name].deltas:
            touching.setdefault(delta.capability, []).append(name)
    drafts = {cap for cap, names in touching.items() if any(not named[n].archived for n in names)}
    for capability in sorted({*published, *drafts}):
        names = touching.get(capability, [])
        concepts.append(Node(
            id=f"spec:{capability}",
            label=capability,
            deps=[f"change:{name}" for name in names],
            meta=_meta(
                kind="spec", state="published" if capability in published else "draft", path=published.get(capability),
                modified_by=[name for name in names if not named[name].archived],
            ),
        ))

    graph = Graph(primitives=sorted(documents, key=lambda n: n.id), concepts=concepts, applications=applications)
    return Roadmap(graph, spec.warnings)


def roadmap_text(root: str | Path) -> tuple[str, list[str]]:
    """(the graph.yaml text, reading warnings). The same files give the same text."""
    roadmap = build_roadmap(root)
    return to_yaml(roadmap.graph), roadmap.warnings


def load_roadmap(path: str | Path) -> dict:
    """A roadmap file as plain, JSON-ready data for display:
    {milestones: [{id, goal, target, progress, must: [item], optional: [item]}], specs: [...], unassigned: [item]}
    where item = {change, size, state, tasks: {done, total}, archived_on}."""
    graph = load_graph(path)
    nodes = {node.id: node for node in graph.nodes()}
    if any(node.meta.get("kind") not in ("change", "spec", "milestone") for node in [*graph.concepts, *graph.applications]):
        raise RoadmapError(f"{path}: not a roadmap graph")
    if graph.primitives and not (graph.concepts or graph.applications):
        raise RoadmapError(f"{path}: not a roadmap graph")

    def item(name: str, size: str | None = None) -> dict:
        meta = nodes[f"change:{name}"].meta
        return {"change": name, "size": size, "state": meta["state"],
                "tasks": meta.get("tasks", {"done": 0, "total": 0}), "archived_on": meta.get("archived_on")}

    def names(node: Node) -> list[str]:
        return [dep.removeprefix("change:") for dep in node.deps]

    try:
        return {
            "milestones": [
                {"id": n.id.removeprefix("milestone:"), "goal": n.meta.get("goal"), "target": n.meta.get("target"),
                 "progress": n.meta["progress"],
                 **{key: [item(i["change"], i.get("size")) for i in n.meta[key]] for key in ("must", "optional")}}
                for n in graph.applications
            ],
            "specs": [
                {"id": n.id.removeprefix("spec:"), "state": n.meta["state"], "path": n.meta.get("path"),
                 "changes": names(n), "modified_by": n.meta["modified_by"]}
                for n in graph.concepts if n.meta["kind"] == "spec"
            ],
            "unassigned": [
                item(n.id.removeprefix("change:"))
                for n in graph.concepts if n.meta["kind"] == "change" and "milestone" not in n.meta
            ],
        }
    except (KeyError, TypeError) as e:
        raise RoadmapError(f"{path}: not a roadmap graph (missing {e})") from e
