"""An OpenSpec root's specs and changes as plain data.

The root is the folder that holds `openspec/`. Reading parses files only: nothing is written and the `openspec` command is
not called. Every path in the result is relative to `openspec/`. Moved here from work-graph's `openspec_graph.py`, so that
tools agree on what the artifacts say.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

DOCUMENTS = ("explore", "proposal", "security", "design", "tasks", "verify", "review")  # the `<change>/<kind>.md` files

_REQ = re.compile(r"^###\s+Requirement:\s*(.+?)\s*$")
_SCEN = re.compile(r"^####\s+Scenario:\s*(.+?)\s*$")
_H2 = re.compile(r"^##\s+(.+?)\s*$")
_HEADING = re.compile(r"^#{1,6}\s")
# As the `openspec` CLI counts: any list item starting with a box of at most one character (not a link); only `x` is done.
_TASK = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s*\[\s*([^\]\s]?)\s*\](?!\()(.*)$")
_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})-")
_DELTA_OP = re.compile(r"^(ADDED|MODIFIED|REMOVED|RENAMED)\s+Requirements$", re.I)
_RENAME = re.compile(r"(FROM|TO):\s*`?(?:###\s*Requirement:\s*)?(.+?)`?\s*$")
_STORE_ID = re.compile(r"^id:\s*['\"]?([^\s'\"#]+)", re.M)


@dataclass(frozen=True)
class Document:
    path: str
    text: str


@dataclass(frozen=True)
class Spec:
    """A published capability (`openspec/specs/<capability>/spec.md`)."""

    capability: str
    path: str
    text: str


@dataclass(frozen=True)
class Delta:
    """A change's spec delta for one capability."""

    capability: str
    path: str
    text: str


@dataclass
class Change:
    folder: str  # as on disk; an archived one starts with its date
    archived: bool
    path: str
    documents: dict[str, Document] = field(default_factory=dict)  # kind (see DOCUMENTS) -> document
    deltas: list[Delta] = field(default_factory=list)

    @property
    def archived_on(self) -> str | None:
        match = _DATE.match(self.folder) if self.archived else None
        return match.group(1) if match else None

    @property
    def name(self) -> str:
        """The folder name without the archive date."""
        return _DATE.sub("", self.folder) if self.archived else self.folder

    @property
    def tasks(self) -> list[tuple[bool, str]]:
        return parse_tasks(self.documents["tasks"].text) if "tasks" in self.documents else []

    @property
    def tasks_done(self) -> int:
        return sum(1 for done, _ in self.tasks if done)

    @property
    def tasks_total(self) -> int:
        return len(self.tasks)


@dataclass
class OpenSpec:
    store: str | None  # the store id, when the root is a store
    specs: list[Spec]  # by capability
    changes: list[Change]  # active by folder, then archived by folder
    warnings: list[str]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "x"


def repo_of_change(folder: str) -> str | None:
    """`2026-12-10-zinet__code-review` and `zinet__code-review` -> `zinet`; no `__` -> None. (The repo may hold `-` or `_`.)"""
    name = _DATE.sub("", folder)
    return name.rsplit("__", 1)[0] if "__" in name else None


def canonical_change(folder: str, repo: str | None) -> str:
    """`<repo>__<change>`, with the date first when archived, so two repos' `fix-tests` stay apart. A name that already has
    `__` is kept as it is."""
    if not repo or repo_of_change(folder):
        return folder
    date = _DATE.match(folder)
    head = date.group(0) if date else ""
    return f"{head}{repo}__{folder[len(head):]}"


def store_id(root: Path) -> str | None:
    """The id in `<root>/.openspec-store/store.yaml`; None when the folder is not a store."""
    try:
        match = _STORE_ID.search((Path(root) / ".openspec-store" / "store.yaml").read_text(encoding="utf-8"))
    except OSError:
        return None
    return match.group(1) if match else None


def parse_tasks(text: str) -> list[tuple[bool, str]]:
    """(done, label) for every task line."""
    matches = (_TASK.match(line) for line in text.splitlines())
    return [(m.group(1).lower() == "x", m.group(2).strip()) for m in matches if m]


def words(lines: list[str]) -> str:
    """Markdown lines as one line of text, without list markers and bold."""
    return " ".join(re.sub(r"^\s*[-*]\s+", "", line).replace("**", "").strip() for line in lines if line.strip())


def section(text: str, title: str) -> str:
    """The text under `## <title>` up to the next `## ` heading."""
    out, on = [], False
    for line in text.splitlines():
        match = _H2.match(line)
        if match:
            on = match.group(1).strip().lower() == title.lower()
            continue
        if on:
            out.append(line)
    return words(out)


def parse_markdown(text: str) -> dict:
    """A spec or a spec delta -> {purpose, requirements: [{name, op, statement, scenarios: [{name, summary}]}], bad_ops}.
    `op` is set inside a delta's `## ADDED|MODIFIED|REMOVED|RENAMED Requirements` sections (None in a published spec)."""
    purpose: list[str] = []
    reqs: list[dict] = []
    bad_ops: list[str] = []
    heading, op = "", None
    cur = scen = None
    renames: list[str] = []
    fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
        elif not fence:
            m = _H2.match(line)
            if m:
                heading, cur, scen = m.group(1), None, None
                delta = _DELTA_OP.match(heading)
                op = delta.group(1).upper() if delta else None
                if not delta and re.match(r"^\w+\s+Requirements$", heading):
                    bad_ops.append(heading)
                continue
            m = _REQ.match(line)
            if m:
                cur = {"name": m.group(1), "op": op, "lines": [], "scenarios": []}
                reqs.append(cur)
                scen = None
                continue
            m = _SCEN.match(line)
            if m and cur is not None:
                scen = {"name": m.group(1), "lines": []}
                cur["scenarios"].append(scen)
                continue
            if _HEADING.match(line):
                scen = None  # any other heading ends the scenario body
                continue
            if op == "RENAMED":
                rename = _RENAME.search(line)
                if rename:
                    renames.append(rename.group(2))
        if scen is not None:
            scen["lines"].append(line)
        elif cur is not None:
            cur["lines"].append(line)
        elif heading.lower() == "purpose":
            purpose.append(line)
    out = [
        {"name": r["name"], "op": r["op"], "statement": words(r["lines"]),
         "scenarios": [{"name": s["name"], "summary": words(s["lines"])} for s in r["scenarios"]]}
        for r in reqs
    ]
    for old, new in zip(renames[0::2], renames[1::2]):
        out.append({"name": f"{old} -> {new}", "op": "RENAMED", "statement": "", "scenarios": []})
    return {"purpose": words(purpose), "requirements": out, "bad_ops": bad_ops}


def read_openspec(root: str | Path, files: Iterable[Path] | None = None) -> OpenSpec:
    """The specs and changes under `<root>/openspec/`.

    `files` limits reading to those paths (under `root`), for a caller with its own ignore rules. Without it the whole folder
    is read, and a change folder that holds no markdown yet is listed too.
    """
    root = Path(root)
    base = root / "openspec"
    specs: list[Spec] = []
    changes: dict[tuple[bool, str], Change] = {}
    warnings: list[str] = []

    def change(archived: bool, folder: str) -> Change:
        path = f"changes/archive/{folder}" if archived else f"changes/{folder}"
        return changes.setdefault((archived, folder), Change(folder, archived, path))

    if files is None:
        for parent, archived in ((base / "changes", False), (base / "changes" / "archive", True)):
            if parent.is_dir():
                for child in parent.iterdir():
                    if child.is_dir() and not child.name.startswith(".") and (archived or child.name != "archive"):
                        change(archived, child.name)
        files = base.rglob("*.md")

    for file in sorted(Path(f) for f in files):
        if not file.is_relative_to(base) or file.suffix != ".md" or file.is_dir():
            continue
        parts = file.relative_to(base).parts
        path = "/".join(parts)
        is_spec = len(parts) >= 3 and parts[0] == "specs" and parts[-1] == "spec.md"
        folder, tail, archived = None, (), False
        if len(parts) >= 3 and parts[0] == "changes":
            archived = parts[1] == "archive"
            if not archived:
                folder, tail = parts[1], parts[2:]
            elif len(parts) >= 4:
                folder, tail = parts[2], parts[3:]
        kind = tail[0][:-3] if len(tail) == 1 and tail[0][:-3] in DOCUMENTS else None
        is_delta = len(tail) >= 3 and tail[0] == "specs" and tail[-1] == "spec.md"
        if not (is_spec or kind or is_delta):
            continue
        try:
            text = file.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            warnings.append(f"openspec/{path}: cannot read ({e})")
            continue
        if is_spec:
            specs.append(Spec("/".join(parts[1:-1]), path, text))
        elif kind:
            change(archived, folder).documents[kind] = Document(path, text)
        else:
            change(archived, folder).deltas.append(Delta("/".join(tail[1:-1]), path, text))

    for found in changes.values():
        found.documents = {kind: found.documents[kind] for kind in DOCUMENTS if kind in found.documents}
    return OpenSpec(
        store=store_id(root),
        specs=sorted(specs, key=lambda s: s.capability),
        changes=[changes[key] for key in sorted(changes)],
        warnings=warnings,
    )
